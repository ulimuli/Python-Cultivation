"""Need-driven clan contracts with treasury escrow and persistent consequences."""
import copy
import math

from clans import clan_key, ensure_clans, sync_legacy
from clan_offices import occupied_time
from economy import DAY, resource
from cultivation import rank_of
from player_schedule import action_time


def share_of(total, size):
    return (total+size-1)//size


def personal_reward(game, offer):
    party = game.teams.player
    size = 1+len(party['members']) if party and party['clan']==offer['clan'] else 1
    member = game.clans['member']==offer['clan']
    return share_of(offer['reward'],size), share_of(offer['merit'],size) if member else 0, size


def posting_groups(offers):
    """Collapse interchangeable postings only. Keep the actual IDs available for claims."""
    groups = {}
    for offer in offers:
        key = tuple((k,repr(v)) for k,v in sorted(offer.items()) if k not in ('id','token'))
        groups.setdefault(key,[]).append(offer)
    return list(groups.values())


class ClanMissions:
    def __init__(self, game):
        self.game = game
        self.active = None
        self.cooldowns = {}
        self.history = []
        from mission_hall import MissionHall
        self.hall = MissionHall(self)

    @property
    def now(self):
        return int(action_time(self.game))

    def here(self):
        loc = self.game.loc_sys
        if loc.ttt:
            return None
        tribe = loc.active_tribe()
        if tribe is None:
            return None
        return clan_key(loc.place_coord, tribe['name']), tribe

    def board(self):
        here = self.here()
        if here is None:
            return []
        key, tribe = here
        market, population = tribe['market'], tribe['market'].population
        state = ensure_clans(self.game)
        entry = state['records'][key]
        if entry['relation'] <= -25 or population.total == 0:
            return []
        if self.game.loc_sys.caravans.world_active:
            from field_combat import student_offer, can_student_accept
            offers = [o for o in self.hall.available(key) if entry['people'].get(o['issuer'],0) > -25]
            training = student_offer(self.game)
            if training: offers.insert(0,training)
            if self.game.academy['status'] == 'Student':
                offers = [o for o in offers if can_student_accept(self.game,o)]
            return offers
        jobs = []
        network = self.game.loc_sys.caravans
        def post(kind, title, reason, reward, merit, role, deadline_days=14, **fields):
            if (network.world_active and key not in network.hubs and kind == 'supplies'
                    and market.goods.get(fields.get('item'),{}).get('category') not in (market.specialty,'Food path')):
                return
            if self.now < self.cooldowns.get(key+'|'+kind, 0):
                return
            host = population.officeholder(role)
            if host is None or entry['people'].get(host['id'], 0) <= -25:
                return
            if reward > market.coins:
                return
            jobs.append(dict(id=key+'|'+kind, clan=key, coord=list(self.game.cur_loc),
                             clan_name=tribe['name'], kind=kind, title=title, reason=reason,
                             reward=reward, merit=merit, issuer=host['id'], role=role,
                             deadline=self.now+deadline_days*DAY, rank=1, **fields))
        incoming = network.incoming(key,resource('Food path')['item'])
        shortfall = max(0, population.total*30-population.food-incoming)
        if shortfall >= 1000:
            quantity = min(40000,max(1000,shortfall))
            value = resource('Food path')['value']
            post('provisions', 'Replenish the clan granary',
                 f"Reserve covers {population.food/max(1,population.total):.1f} days; harvest {population.summary()['harvest']:,} / need {population.total:,} daily.",
                 math.ceil(quantity*value)+max(4,quantity//2000), 8, 'Treasury steward',
                 item=resource('Food path')['item'], quantity=quantity, member=False)
        # Supply shortages are actual empty workshop stocks, not random fetch tasks.
        candidates = [resource(group) for group in ('Metal path', 'Wood path', 'Earth path', 'Water path')
                      if group != market.specialty and market.goods[resource(group)['item']]['amount']+
                      sum(s['quantity'] for s in network.shipments.values() if s['target'] == key and s['item'] == resource(group)['item']) < 2500]
        if candidates:
            wanted = min(candidates, key=lambda item: (market.goods[item['item']]['amount'], item['item']))
            quantity = min(3000, market.capacity-market.goods[wanted['item']]['amount'])
            suppliers = [(r, network.market(r['b'] if r['a'] == key else r['a']))
                         for r in network.routes.values() if key in (r['a'], r['b'])]
            suppliers = [(r, m) for r, m in suppliers if m.goods.get(wanted['item'], {}).get('amount', 0) >= quantity]
            supplier = min(suppliers, key=lambda pair: pair[0]['days'], default=None)
            hint = (f" Known supplier at {supplier[0]['end'] if supplier[0]['a'] == key else supplier[0]['start']}; {supplier[0]['days']} caravan days each way."
                    if supplier else ' Search other village markets for supplies.')
            post('supplies', 'Supply village workshops', f"Only {market.goods[wanted['item']]['amount']} units of {wanted['category']} remain for tools and repairs.",
                 math.ceil(quantity*wanted['value'])+8, 6, 'Treasury steward',
                 deadline_days=max(14, supplier[0]['days']*2+5) if supplier else 30,
                 item=wanted['item'], quantity=quantity, member=False)
            if jobs and jobs[-1]['kind'] == 'supplies':
                jobs[-1]['reason'] += hint
        routes = [r for r in network.routes.values() if key in (r['a'], r['b'])]
        if routes:
            route = max(routes, key=lambda r: network.danger(r))
            if network.security(route) < 50 or network.danger(route) >= 20:
                post('patrol', 'Patrol the mountain trails',
                     f"Route danger {network.danger(route)}%; security {network.security(route)}/100. Patrols suppress beast pressure and watch the crossing.",
                     8, 10, 'Guard captain', route=route['id'], hours=8, member=True)
        if self.now < self.cooldowns.get(key+'|escort', 0):
            return jobs
        for shipment in network.shipments.values():
            if shipment['source'] == key and shipment['stage'] == 'Preparing' and not shipment['escort']:
                host = population.officeholder('Caravan merchant')
                if host is not None and entry['people'].get(host['id'], 0) > -25:
                    jobs.append(dict(id=key+'|escort|'+shipment['id'], clan=key, coord=list(self.game.cur_loc),
                                     clan_name=tribe['name'], kind='escort', title='Escort a funded caravan',
                                     reason=f"{shipment['original']} units of {shipment['item']} to {shipment['target']}. The cargo and freight have already been paid.",
                                     reward=shipment['escort_pay'], merit=12, issuer=host['id'], role='Caravan merchant',
                                     deadline=(shipment['arrival_day']+3)*DAY, rank=max(1, market.goods[shipment['item']]['rank']),
                                     shipment=shipment['id'], member=True))
        return jobs

    def accept(self, ident):
        from academy import restricted
        if restricted(self.game) and not self.game.academy.get('journey'):
            return 'Graduate from the academy before accepting field contracts.'
        self.expire()
        if self.active:
            return 'Finish or abandon your current contract first.'
        offer = next((m for m in self.board() if m['id'] == ident), None)
        if offer is None:
            return 'This contract is no longer available. Refresh the board.'
        from field_combat import can_student_accept, state as journey
        if restricted(self.game) and not can_student_accept(self.game,offer):
            return 'Complete your academy practical lessons before taking supervised local contracts.'
        if self.game.academy['status'] == 'Student' and not self.game.teams.ready(offer['clan'])[0]:
            return 'Return to the academy group lesson to form four ready classmates.'
        local_contract = offer.get('hall') and offer['kind'] != 'escort'
        if local_contract:
            loc = self.game.loc_sys
            here = self.here()
            if (here is None or here[0] != offer['clan'] or getattr(loc,'ttt',0)
                    or getattr(loc,'cur_plc',None) != 'Mission Board'
                    or getattr(loc,'cur_col',None) != here[1]['name']):
                return 'Travel to the issuing clan’s Mission Board to accept this local contract.'
            from village_missions import destination
            layout = self._local_layout(here[1])
            coord = destination(layout,offer,loc.caravans)[2]
            if coord is None:
                return 'This local assignment has no reachable village site.'
            offer.update(local_mission_version=1,layout_version=3,local_site=list(coord),work_done=False,
                         work_started=None,work_finished=None,work_result=None)
        entry = ensure_clans(self.game)['records'][offer['clan']]
        member = self.game.clans['member'] == offer['clan']
        if offer['member'] and not member:
            return 'This field assignment is reserved for members of the issuing clan.'
        if rank_of(self.game.rea) < offer['rank']:
            return f"This contract needs cultivation Rank {offer['rank']}."
        if self.game.teams.player and self.game.teams.player['clan'] == offer['clan']:
            ready,message = self.game.teams.ready(offer['clan'])
            if not ready: return message
            offer['team'] = self.game.teams.player['members'][:]
        elif self.game.academy['status'] == 'Graduated' and offer['member']:
            return 'Form a five-person group before accepting a field assignment.'
        if offer['kind'] == 'discovery':
            if len(self.game.gu.state['worms']) >= 10000: return 'Make room in your personal Gu ledger before accepting a discovery.'
            wild = self.game.gu.state['markets'][offer['clan']]['wild']
            if wild.get(offer['gu_definition'], 0) < 1: return 'Another group already claimed this wild specimen.'
        if offer['kind'] == 'escort':
            self.game.loc_sys.caravans.shipments[offer['shipment']]['escort'] = True
            offer['escrow'] = 0  # The wage is already inside the convoy's freight escrow.
        else:
            market = self.game.loc_sys.active_market()
            if market.coins < offer['reward']:
                return 'The clan treasury can no longer fund this contract. Refresh the board.'
            market.coins -= offer['reward']
            offer['escrow'] = offer['reward']
        offer['accepted'] = self.now
        if offer['kind'] == 'discovery': wild[offer['gu_definition']] -= 1
        self.active = offer
        opening = journey(self.game)
        if offer.get('student_patrol') and opening:
            opening['battle'] = None
        if offer.get('hall'): self.hall.claimed(offer)
        return ('Contract accepted. Travel to its local site, carry out the work, then return to the Mission Board to report. Reward remains reserved.'
                if local_contract else 'Contract accepted. Reward reserved; report before the deadline.')

    def _local_layout(self, tribe):
        local = self.game.loc_sys
        callback = getattr(local,'village_scene',None)
        if callback is not None:
            return callback(tribe).layout
        from frontier import Frontier
        pop = tribe['market'].population
        return Frontier(pop.seed,specialty=tribe['market'].specialty)

    def required_site(self):
        mission = self.active
        return tuple(mission['local_site']) if mission and mission.get('local_mission_version') == 1 else None

    def _begin_work(self):
        if self.active and self.active.get('local_mission_version') == 1:
            self.active['work_started'] = self.now

    def _work_succeeded(self, message):
        mission = self.active
        if mission.get('local_mission_version') != 1:
            return self._close(True,message)
        mission.update(work_done=True,work_finished=self.now,work_result=message)
        return message+' Return to the Mission Board to report; the reward is still reserved.'

    def report(self):
        """Only the issuing hall releases a completed local contract's escrow."""
        self.expire()
        mission = self.active
        if mission is None:
            return 'No active contract.'
        if mission.get('local_mission_version') != 1:
            return self.complete()
        if not mission.get('work_done'):
            return 'Travel to the mission site and carry out the assignment before reporting.'
        here = self.here()
        loc = self.game.loc_sys
        if (here is None or here[0] != mission['clan'] or getattr(loc,'ttt',0)
                or loc.cur_plc != 'Mission Board' or loc.cur_col != here[1]['name']):
            return 'Return to the issuing clan’s Mission Board to report and collect the reserved reward.'
        if mission.get('team'):
            ready,message = self.game.teams.ready(mission['clan'])
            if not ready:
                return self._close(False,message)
        if mission['kind'] == 'discovery' and len(self.game.gu.state['worms']) >= 10000:
            return 'Make room in your personal Gu ledger before reporting this discovery.'
        return self._close(True,mission['work_result']+' Report accepted; the reserved reward is released.')

    def _close(self, success, reason):
        mission = self.active
        from field_combat import finished
        finished(self.game,mission,success)
        network = self.game.loc_sys.caravans
        market = network.market(mission['clan'])
        entry = ensure_clans(self.game)['records'][mission['clan']]
        if mission['kind'] == 'discovery':
            if success:
                uid = self.game.gu.acquire(mission['gu_definition'])
                self.game.gu.log(f"Discovered {self.game.gu.data['worms'][mission['gu_definition']]['name']} #{uid} in the local region.")
                reason += ' The unrefined Gu is now in your living Gu inventory; feeding starts immediately.'
            else: self.game.gu.state['markets'][mission['clan']]['wild'][mission['gu_definition']] += 1
        if success:
            size = len(mission.get('team',[]))+1
            share = share_of(mission['escrow'],size)
            self.game.loc_sys.primeval_stones += share
            market.population.household_stones += mission['escrow']-share
            if mission['kind'] == 'escort' and mission.get('team'):
                # settle_escort transfers the whole reserved wage before closing.
                own = share_of(mission['reward'],size)
                self.game.loc_sys.primeval_stones -= mission['reward']-own
                market.population.household_stones += mission['reward']-own
            entry['relation'] = min(100, entry['relation']+3)
            if self.game.clans['member'] == mission['clan']:
                merit = share_of(mission['merit'],size)
                entry['merit'] += merit
                entry['contribution'] += merit
            if mission.get('team'):
                self.game.teams.player['completed'] += 1
                self.game.teams.player['cohesion'] = min(100,self.game.teams.player['cohesion']+5)
                for serial in mission['team']:
                    person = market.population.resident(serial)
                    if person: entry['people'][person['id']] = min(100,entry['people'].get(person['id'],0)+2)
                earned_stones = share_of(mission['reward'],size)
                earned_merit = share_of(mission['merit'],size) if self.game.clans['member'] == mission['clan'] else 0
                reason += f' Reward figures are the group total; your share is {earned_stones} stones and {earned_merit} contribution/merit.'
            # Succession never receives somebody else's personal favor.
            host = market.population.resident(int(mission['issuer'].rsplit('/', 1)[1]))
            if host:
                entry['people'][host['id']] = min(100, entry['people'].get(host['id'], 0)+4)
        else:
            market.coins += mission['escrow']
            entry['relation'] = max(-100, entry['relation']-2)
        if mission.get('hall'):
            self.hall.finished(mission,success,self.now//DAY)
            party = self.game.teams.player
            if mission.get('team') and party:
                from resident_life import report
                share = mission['reward']-(mission['reward']+len(mission['team']))//(len(mission['team'])+1)
                report(market,mission['team'],success,share if success else 0,mission['merit'],
                       self.now,party.get('roles',{}),mission.get('accepted',self.now))
                self.game.teams.record_result(mission['clan'],party.get('source_group') or party.get('id'),
                                              success,mission['reward'] if success else 0,mission['merit'] if success else 0)
        else:
            self.cooldowns[mission['clan']+'|'+mission['kind']] = self.now+7*DAY
        history = {'title': mission['title'], 'result': 'Completed' if success else 'Failed',
                   'reason': reason, 'time': self.now, 'reward': mission['reward'] if success else 0}
        if mission.get('local_mission_version') == 1 and mission.get('team') and mission.get('work_started') is not None:
            # Returning before midnight does not give the party a second full
            # day of ordinary farm/workshop output at the next harvest.
            history.update(local_mission_version=1,clan=mission['clan'],
                           members=mission['team'][:],start_at=mission['accepted'],return_at=self.now)
        self.history.append(history)
        self.history = self.history[-30:]
        self.active = None
        sync_legacy(self.game)
        self.game.refresh_stats()
        changed = getattr(self.game.loc_sys,'village_mission_changed',None)
        if changed is not None:
            changed()
        return reason

    def abandon(self, reason='Contract abandoned; reward returned and clan relations -2.'):
        if not self.active:
            return 'No active contract.'
        from field_combat import active, turn
        if active(self.game): return turn(self.game,'retreat')
        if self.active['kind'] == 'escort':
            self.game.loc_sys.caravans.settle_escort(self.active['shipment'], self.game.loc_sys, False)
        return self._close(False, reason)

    def expire(self):
        if self.active and self.active['member'] and (self.game.clans or {}).get('member') != self.active['clan']:
            return self.abandon('Issuing-clan membership ended; reserved reward returned and clan relations -2.')
        if self.active and self.now > self.active['deadline']:
            return self.abandon('Contract expired; reserved reward returned and clan relations -2.')
        return None

    def complete(self):
        self.expire()
        if not self.active:
            return 'No active contract.'
        mission = self.active
        if mission.get('local_mission_version') == 1 and mission.get('work_done'):
            return 'The work is already completed. Return to the Mission Board to report and collect the reserved reward.'
        if mission.get('team'):
            ready,message = self.game.teams.ready(mission['clan'])
            if not ready: return message
        here = self.here()
        if here is None or here[0] != mission['clan']:
            return 'Return to the issuing clan before reporting or joining your assignment.'
        loc = self.game.loc_sys
        market = here[1]['market']
        if mission.get('local_mission_version') == 1:
            from village_missions import coordinate_for_place
            layout = self._local_layout(here[1])
            place = layout.landmark(loc.cur_plc)
            position = coordinate_for_place(loc.cur_plc) or (place.entrance if place is not None else None)
            if getattr(loc,'ttt',0) or position != self.required_site():
                return 'Travel to this mission’s local site before carrying out the assignment.'
        if mission.get('student_patrol'):
            from field_combat import start_patrol
            return start_patrol(self.game)
        effects = self.game.teams.group_effects(mission['clan']) if mission.get('hall') and mission.get('team') else dict(duration_multiplier=1.0,route_security=0)
        if mission['kind'] == 'discovery':
            seconds = math.ceil(mission['hours']*3600*effects['duration_multiplier'])
            if self.now+seconds > mission['deadline']: return 'There is not enough time left to search this habitat.'
            if len(self.game.gu.state['worms']) >= 10000: return 'Make room in your personal Gu ledger first.'
            ready,message,_ = self.game.gu.activate_combat(required=True)
            if not ready: return message
            self._begin_work()
            occupied_time(self.game, seconds, trading=False)
            if self.active is None: return 'The search contract expired during the expedition.'
            if mission.get('team'):
                ready,message = self.game.teams.ready(mission['clan'])
                if not ready: return self._close(False,message)
            return self._work_succeeded(f"{mission['title']} completed; group reward {mission['reward']} primeval stones.")
        if mission.get('hall') and mission['kind'] in ('watch','repair'):
            seconds = math.ceil(mission['hours']*3600*effects['duration_multiplier'])
            if self.now+seconds > mission['deadline']:
                return 'There is not enough time left to complete this duty.'
            materials = []
            for name,count in mission.get('materials',{}).items():
                item = next((i for i in self.game.user_items if i['item'] == name),None)
                if item is None or item['amount'] < count:
                    return f'Bring {count} {name} for this repair.'
                materials.append((item,count))
            if mission['kind'] == 'watch' and (self.game.gu.state['school']['required'] or self.game.gu.state['next_id']):
                ready,message,_ = self.game.gu.activate_combat(required=True)
                if not ready: return message
            for item,count in materials: item['amount'] -= count
            self._begin_work()
            occupied_time(self.game,seconds,trading=False)
            # The full work interval may expose a teammate's starvation/death.
            if self.active is None: return 'The duty expired during the work.'
            if mission.get('team'):
                ready,message = self.game.teams.ready(mission['clan'])
                if not ready: return self._close(False,message)
            work = dict(mission,security_gain=mission.get('security_gain',1)+effects['route_security'])
            self.hall.effect(work,self.now//DAY)
            return self._work_succeeded(f"{mission['title']} completed; group reward {mission['reward']} primeval stones.")
        if mission['kind'] in ('provisions', 'supplies'):
            if self.now+3600 > mission['deadline']:
                return 'There is not enough time left to finish registering this delivery.'
            item = next((i for i in self.game.user_items if i['item'] == mission['item']), None)
            if item is None or item['amount'] < mission['quantity']:
                return f"Bring {mission['quantity']} {mission['item']}."
            if mission['kind'] == 'provisions':
                rations = mission['quantity']
                if market.population.total*90-market.population.food < rations:
                    return 'The granary lacks room for this delivery. Keep the goods or abandon the contract.'
                market.population.food += rations
            else:
                stock = market.goods[mission['item']]
                if stock['amount']+mission['quantity'] > market.capacity:
                    return 'The workshop store is full; this delivery cannot be accepted yet.'
                stock['amount'] += mission['quantity']
            item['amount'] -= mission['quantity']
            self._begin_work()
            occupied_time(self.game, 3600)
            if self.active is None: return 'The delivery contract ended during registration.'
            return self._work_succeeded(f"Delivery completed: {mission['reward']} primeval stones, clan relations +3; members gain {mission['merit']} merit/contribution.")
        if mission['kind'] == 'patrol':
            seconds = math.ceil(mission['hours']*3600*effects['duration_multiplier'])
            if self.now+seconds > mission['deadline']:
                return 'There is not enough time left to complete this patrol.'
            if self.game.gu.state['school']['required'] or self.game.gu.state['next_id']:
                ready,message,_ = self.game.gu.activate_combat(required=True)
                if not ready: return message
            self._begin_work()
            occupied_time(self.game, seconds,trading=False)
            if self.active is None: return 'The patrol expired during the journey.'
            if mission.get('hall') and mission.get('team'):
                ready,message = self.game.teams.ready(mission['clan'])
                if not ready: return self._close(False,message)
            network = loc.caravans
            route = network.routes[mission['route']]
            bonus = mission.get('security_gain',35 if mission.get('team') else 25)+effects['route_security']
            route['security'] = min(100, network.security(route)+bonus)
            route['secured_day'] = network.day
            return self._work_succeeded(f"Patrol completed: route security +{bonus}; {mission['reward']} primeval stones and {mission['merit']} merit/contribution.")
        network = loc.caravans
        shipment = network.shipments.get(mission['shipment'])
        if shipment is None or shipment['stage'] != 'Preparing':
            return self.abandon('The caravan departed without you; contract failed.')
        if loc.cur_plc != 'Caravan Hall':
            return 'Travel to the Caravan Hall to join the convoy.'
        if (shipment['arrival_day']+1)*DAY > mission['deadline']:
            return self.abandon('The delayed convoy cannot meet the contract deadline; reserved wage returned.')
        target = shipment['target']
        if self.game.gu.state['school']['required'] or self.game.gu.state['next_id']:
            ready,message,_ = self.game.gu.activate_combat(required=True)
            if not ready: return message
        shipment['joined'] = True
        if mission.get('team'): shipment['group_bonus'] = effects['route_security'] if mission.get('hall') else 5
        # Joining occupies the full journey, including muster and at most one fog delay.
        occupied_time(self.game, max(1, (shipment['arrival_day']+1)*DAY-self.now),trading=False)
        if self.active is None:
            return 'The escort contract expired during the delay.'
        if shipment['stage'] != 'Unloading':
            shipment['joined'] = False
            return 'The convoy is delayed; its wage remains reserved.'
        success = shipment['lost'] < shipment['original']
        team_message = ''
        if mission.get('hall') and mission.get('team'):
            team_ready,team_message = self.game.teams.ready(mission['clan'])
            success = success and team_ready
        network.settle_escort(shipment['id'], loc, success)
        route = network.routes[shipment['route']]
        coord = route['end'] if target == route['b'] else route['start']
        self.game.arrive_with_caravan(tuple(coord), target)
        return self._close(success, ('Convoy delivered' if success else team_message or 'Convoy cargo lost')+
                           f": {shipment['original']-shipment['lost']} units arrived, {shipment['lost']} lost; escort wage {mission['reward'] if success else 0} primeval stones.")

    def to_state(self):
        state = {'version': 1, 'active': self.active, 'cooldowns': self.cooldowns, 'history': self.history}
        if self.game.loc_sys.caravans.world_active:
            state.update(version=2,hall=self.hall.to_state())
        return copy.deepcopy(state)

    def restore(self, state):
        for key in ('active', 'cooldowns', 'history'):
            setattr(self, key, copy.deepcopy(state[key]))
        if 'hall' in state: self.hall.restore(state['hall'])
