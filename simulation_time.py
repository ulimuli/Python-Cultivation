"""The single owner of game-time advancement, events and cooperative Tk jobs.

Calendar fields on Game/Loc_sys are compatibility views. The elapsed clock is
stored here; subsystem ledgers keep only their last-settled dates and deadlines.
Realtime speed changes requested time, never the order or rules of simulation.
"""
from dataclasses import dataclass
from functools import wraps
import time
import tkinter as tk
import os
from tkinter import ttk
from Time import Timming
from clan_offices import BY_PLACE
from simulation_schedule import DAY, HOUR, MINUTE


def time_action(function):
    """UI actions wait for settlement before reading or changing game ledgers."""
    @wraps(function)
    def guarded(owner,*args,**kwargs):
        game = getattr(owner,'game',None) or getattr(getattr(owner,'local',None),'game',None) or owner
        if (getattr(game,'wild',None) or {}).get('dead') and function.__name__ not in ('show','show_character','save_game','close_inv'):
            return None
        engine = game.__dict__.get('_simulation_time')
        if engine is not None and engine.busy:
            if not game._simulation_failed:
                game.defer_until_time_idle(lambda:guarded(owner,*args,**kwargs),
                    pause=getattr(getattr(game,'display_settings',None),'pause_on_menus',False))
            return None
        controls = getattr(game,'time_controls',None)
        if controls is not None and getattr(getattr(game,'display_settings',None),'pause_on_menus',False): controls.pause()
        from field_combat import active
        if active(game) and function.__name__ in ('travel','choose_destination','choose_mission_destination',
                'return_to_mission_hall','visit_clan_office','realms','clan_action'):
            game.show_journal()
            return
        result=function(owner,*args,**kwargs)
        if function.__name__ in ('show_character','show_gu','show_academy','show_journal',
                'show_teams','show_missions','show_caravans','show_clan_exchange','sects','inventory'):
            root=getattr(game,'root',None)
            if root is not None:
                from live_panels import manager
                manager(game).watch(function.__name__,lambda:function(owner,*args,**kwargs))
        return result
    return guarded


@dataclass(frozen=True)
class AdvanceResult:
    requested: int
    elapsed: int
    stop_reason: str | None = None


class SimulationTime:
    def __init__(self, game):
        self.game = game
        self._elapsed = int(game.loc_sys.__dict__.get('_economy_time',0))
        self.calendar = getattr(game,'clock',None) or Timming(
            game.dct,game.bls,game.cue,game.second,game.minute,game.hour,
            game.day,game.month,game.year,game.hours)
        game.clock = self.calendar
        for field in ('second','minute','hour','day','month','year'):
            setattr(game.loc_sys,field,getattr(self.calendar,field))
        self.last_stop_reason = None
        self._settled_date = self._date()
        self._mode = None
        self._world_sync_depth = 0
        self._stats_render_at = self._markers_render_at = self._local_render_at = 0.0

    def _settled_steps(self, steps):
        """Share one world barrier across all internal chunks of an action.

        Settlements needed by an event still settle before that event. Other
        villages catch up once, before the action completes or a requested pause
        returns control to menus, saves or another time writer.
        """
        network = self.game.loc_sys.caravans
        calendar = getattr(network, 'calendar_enabled', lambda: False)()
        if not calendar:
            yield from steps
            return
        if self._world_sync_depth == 0:
            # Player actions run between complete world barriers. They can
            # change supplies, assignments or wounds without advancing time;
            # refresh their bounded dependency set before selecting any event.
            network.invalidate_settlements(self._player_dependency_keys())
        self._world_sync_depth += 1
        try:
            yield from steps
        finally:
            self._world_sync_depth -= 1
        # Exceptions fail closed through request_advance's error handler.
        # Teardown must not yield a new transaction after GeneratorExit.
        if self._world_sync_depth == 0:
            yield from network.finish_settlements_steps()
            self.refresh_visuals()

    def _local_keys(self):
        """Current local economic dependencies without opening UI/services."""
        local = self.game.loc_sys
        name = getattr(local, 'cur_col', None)
        if not name:
            return set()
        from clans import clan_key
        key = clan_key(local.place_coord, name)
        return {key} if key in local.caravans.assignments else set()

    def _player_dependency_keys(self):
        game = self.game
        known = game.loc_sys.caravans.assignments
        keys = self._local_keys()
        records = (getattr(game.missions,'active',None),getattr(game.teams,'player',None))
        keys.update(record['clan'] for record in records if record and record.get('clan') in known)
        # Reporting a mission releases labor at a later daily harvest. Its
        # bounded history remains relevant even after the party was dismissed.
        keys.update(row['clan'] for row in getattr(game.missions,'history',())
                    if row.get('local_mission_version')==1 and row.get('clan') in known)
        home = getattr(game,'academy',{}).get('home')
        if home in known:
            keys.add(home)
        return keys

    def _gu_tick(self, trading):
        network = self.game.loc_sys.caravans
        calendar = getattr(network, 'calendar_enabled', lambda: False)()
        keys = self._local_keys() if calendar else ()
        if keys:
            network.settle_dependencies(keys)
        try:
            return self.game.gu.tick(trading=trading)
        finally:
            if keys:
                network.invalidate_settlements(keys)

    @property
    def now(self):
        return self._elapsed

    @property
    def busy(self):
        return getattr(self.game,'_time_active',False) or self.game._simulation_failed

    def _date(self):
        g = self.game
        return f'{g.day:02}.{g.month:02}.{g.year}  {g.hour:02}:{g.minute:02}:{g.second:02}'

    @property
    def calendar_text(self):
        return self._settled_date if self.busy else self._date()

    def refresh_status(self, force=False):
        at = time.monotonic()
        if force or self._mode!='realtime' or at-self._stats_render_at>=.1:
            self.game.refresh_stats()
            self._stats_render_at = at

    def refresh_visuals(self, force=False):
        at = time.monotonic()
        if force or self._mode!='realtime' or at-self._markers_render_at>=.1:
            self.game.update_caravan_markers()
            self._markers_render_at = at
        self.refresh_status(force)

    def refresh_local_view(self, force=False):
        view = self.game.loc_sys.village_view
        at = time.monotonic()
        if (not force and self._mode=='realtime'
                and (at-self._local_render_at<.2 or getattr(view,'_future',None) is not None
                     or getattr(getattr(view,'canvas',None),'_raster_pending',False))):
            # Let a detached crowd query finish instead of canceling it on each
            # clock pulse. Cheap player/route overlays still follow current time.
            view._draw_dynamic()
            return
        view.refresh()
        self._local_render_at = at

    def pause(self):
        """Stop at a complete world step; never abandon a partial settlement."""
        game = self.game
        if game._simulation_failed: return
        if self.busy:
            game._time_stop = True
            game.time_advance_label.configure(text='Pausing after the current time step…')
            return
        game.time_generation = getattr(game,'time_generation',0)+1
        job = getattr(game,'time_job',None)
        if job is not None:
            game.root.after_cancel(job)
        game.time_job = None
        if hasattr(game,'stop_time_button') and game.stop_time_button.winfo_exists():
            game.stop_time_button.configure(state='disabled')
            game.time_advance_label.configure(text='')

    def defer(self, callback, before_leave=False, pause=True):
        game = self.game
        if game._simulation_failed or not self.busy: return False
        game._time_idle_callbacks.append((before_leave,callback))
        if pause:game.cancel_time_advance()
        return True

    def close(self):
        game = self.game
        job = getattr(game,'time_job',None)
        if job is not None:
            game.root.after_cancel(job)
        game.time_job = None
        iterator = getattr(game,'_time_iterator',None)
        if iterator is not None: iterator.close()
        game._time_iterator = None
        game._time_active = False
        self._mode = None

    def request_advance(self, seconds, mode='manual', on_complete=None):
        """Run ordered simulation cooperatively; realtime never takes a Tk grab."""
        game = self.game
        from field_combat import active
        if (getattr(game,'wild',None) or {}).get('dead'):
            self.last_stop_reason = 'You died. Load a save or start a new life.'
            return
        if active(game) and not getattr(game,'_field_turn',False):
            game.show_journal()
            return False
        if self.busy: return False
        if game.academy['status'] == 'Ceremony':
            game.output.insert('end','Complete the awakening ceremony before advancing your student schedule.\n')
            game.show_academy()
            return False
        seconds = int(round(seconds))
        if seconds < 0: raise ValueError('Cannot advance negative time.')
        self.pause()
        started,remaining = self.now,seconds
        self._mode = mode
        game._time_active = True
        game._time_stop = False
        game._time_idle_callbacks = []
        game.stop_time_button.configure(state='normal')
        banner = None
        if mode != 'realtime':
            banner = game._simulation_banner = ttk.Frame(game.root,padding=12,relief='ridge')
            banner.place(relx=.5,rely=.08,anchor='n')
            ttk.Label(banner,text='Advancing the world…').pack(side='left',padx=8)
            ttk.Button(banner,text='Stop',command=game.cancel_time_advance).pack(side='left')
            banner.grab_set(); banner.focus_set()
        reason = None
        def steps():
            nonlocal remaining,reason
            while remaining>0:
                if game._time_stop:
                    reason = 'Paused'; break
                before,was_ready = self.now,game.cue>=game.acr
                traveling = bool(game.loc_sys.ttt)
                amount = min(remaining,(1 if game.loc_sys.caravans.world_active else 7)*DAY)
                if mode=='realtime' and traveling:
                    amount = min(amount,game.loc_sys.trv_r_time)
                yield from self.advance_steps(amount)
                elapsed = self.now-before
                remaining -= elapsed
                game.time_advance_label.configure(text=(f'Advancing time… {remaining/DAY:.1f} days remaining'
                                                        if mode!='realtime' else ''))
                wall_ready = not was_ready and game.cue>=game.acr
                if wall_ready:
                    game.output.insert('end','Time advance stopped: your aperture wall is fully nurtured. Resolve the breakthrough before continuing cultivation.\n')
                    reason = 'Breakthrough ready'
                elif mode=='realtime' and traveling and not game.loc_sys.ttt and not game.player_planner.enabled:
                    reason = 'Arrived at destination'
                elif self.last_stop_reason:
                    reason = self.last_stop_reason
                elif elapsed<amount:
                    reason = 'Event needs attention'
                if game._time_stop or reason:
                    reason = reason or 'Paused'; break
                yield
        iterator = game._time_iterator = self._settled_steps(steps())
        def still_current():
            try:
                return (bool(game.root.winfo_exists()) and bool(game.save_status.winfo_exists())
                        and (game.controller is None or game.controller.game is game))
            except tk.TclError:
                return False
        def finish(error=None):
            nonlocal banner
            game._time_active = False
            game._time_iterator = None
            game.time_job = None
            callbacks,game._time_idle_callbacks = game._time_idle_callbacks,[]
            if error is not None:
                iterator.close()
                game._simulation_failed = True
                game.stop_time_button.configure(state='disabled')
                game.time_advance_label.configure(text='Simulation stopped after an error. Load your last save.')
                if banner is None:
                    banner = game._simulation_banner = ttk.Frame(game.root,padding=12,relief='ridge')
                    banner.place(relx=.5,rely=.08,anchor='n'); banner.grab_set()
                for widget in banner.winfo_children(): widget.destroy()
                ttk.Label(banner,text='The world step failed. Return to the menu and load your last save.').pack(pady=4)
                ttk.Button(banner,text='Main menu' if game.controller else 'Close game',
                           command=game.controller.main_menu if game.controller else game.root.destroy).pack()
                game.save_status.config(text='Simulation failed | Previous save preserved')
                game.output.insert('end',f'Time advance failed: {error}\n')
                game.root.report_callback_exception(type(error),error,error.__traceback__)
                controls = getattr(game,'time_controls',None)
                if controls is not None: controls.pause('Simulation error')
                return
            if banner is not None:
                banner.grab_release(); banner.destroy()
            self.pause()
            self._settled_date = self._date()
            if still_current() and reason:
                self.refresh_visuals(force=True)
                canvas = getattr(game.loc_sys,'canvas',None)
                if canvas is not None and canvas.winfo_exists(): self.refresh_local_view(force=True)
            self._mode = None
            for _,callback in sorted(callbacks,key=lambda item:not item[0]):
                if not still_current(): break
                callback()
            if on_complete is not None and still_current():
                on_complete(AdvanceResult(seconds,self.now-started,reason))
            if still_current():
                view=getattr(game,'aperture_view',None)
                if view is not None and not view._closed:view.refresh()
                view=getattr(game,'daily_plan_view',None)
                if view is not None and not view._closed:view.refresh()
        def pump():
            game.time_job = None
            deadline = time.perf_counter()+.008
            try:
                while time.perf_counter()<deadline: next(iterator)
            except StopIteration:
                finish(); return
            except Exception as exc:
                finish(exc); return
            game.time_job = game.root.after(1,pump)
        game.time_job = game.root.after(1,pump)
        return True

    def advance(self, seconds, stop_for_contract=True, stop_for_gu=True, trading=True):
        if self.busy:
            raise RuntimeError('Wait for the current world step before advancing time again.')
        for _ in self.advance_steps(seconds,stop_for_contract,stop_for_gu,trading):
            pass

    def advance_steps(self, seconds, stop_for_contract=True, stop_for_gu=True, trading=True):
        yield from self._settled_steps(self._advance_steps(seconds,stop_for_contract,stop_for_gu,trading))

    def _advance_steps(self, seconds, stop_for_contract=True, stop_for_gu=True, trading=True):
        game = self.game
        from field_combat import active
        if (getattr(game,'wild',None) or {}).get('dead'):
            self.last_stop_reason = 'You died. Load a save or start a new life.'
            return
        if active(game) and not getattr(game,'_field_turn',False):
            self.last_stop_reason = 'Resolve the encounter in your Journal'
            return
        self.last_stop_reason = None
        seconds = int(round(seconds))
        if seconds < 0:
            raise ValueError('Cannot advance negative time.')
        if stop_for_contract and game.missions.active:
            remaining = game.missions.active['deadline']+1-game.loc_sys.economy_time
            if 0 < remaining < seconds:
                seconds = int(remaining)
                self.last_stop_reason = 'Contract deadline'
                game.output.insert('end','Time advance stopped at your contract deadline.\n')
        from mortal_life import lifetime_end
        death = lifetime_end(game.character)
        end = game.loc_sys.economy_time+seconds
        if death is not None:
            end = min(end,death)
        trade_here=trading
        from opening_story import tick as opening_tick,next_event as opening_event
        opening_tick(game)
        while game.loc_sys.economy_time < end:
            opening_notice=game.academy.get('opening',{}).get('notice') if getattr(game,'_opening_guided',False) else None
            from employment import settle
            settle(game)
            planner=game.player_planner if getattr(game,'daily_schedule',None) else None
            decision=planner.decision() if planner is not None and planner.enabled else None
            if decision and decision.get('stop'):
                self.last_stop_reason=decision['stop']
                break
            trade_here=trading and (not decision or decision.get('trading',True))
            hungry = self._gu_tick(trade_here)
            boundary = game.gu.next_event(end)
            boundary=min(boundary,opening_event(game,end))
            due=game.loc_sys.employment['next_payday']
            if due is not None:boundary=min(boundary,due)
            if decision and decision.get('end') is not None:
                boundary=min(boundary,decision['end'])
            if boundary <= game.loc_sys.economy_time:
                raise RuntimeError('Gu event did not advance the shared clock.')
            amount=int(boundary-game.loc_sys.economy_time)
            game._schedule_decision=decision
            try:
                yield from game._advance_time_chunk_steps(amount)
                if decision: planner.elapsed(amount,decision)
            finally: game._schedule_decision=None
            hungry += self._gu_tick(trade_here)
            opening_tick(game)
            if opening_notice is not None and game.academy['opening']['notice']!=opening_notice:
                self.last_stop_reason='An academy opportunity needs your attention'
                break
            if hungry and stop_for_gu and getattr(getattr(game,'display_settings',None),'pause_on_gu',True):
                self.last_stop_reason = 'Gu needs feeding'
                game.output.insert('end','Time advance stopped: '+', '.join(hungry)+' needs feeding. Open Gu worms to obtain food or change upkeep settings.\n')
                break
        self._gu_tick(trade_here)
        opening_tick(game)
        if death is not None and game.loc_sys.economy_time >= death:
            if not getattr(game,'wild',None):
                from wilderness import new_world
                game.wild = new_world(game)
            game.wild['dead'] = True
            self.last_stop_reason = 'Your lifespan has ended. Open Character to continue.'
            if hasattr(game,'root'):
                game.root.after_idle(game.show_character)
            game.output.insert('end',self.last_stop_reason+'\n')
        # Settle arrivals/completions at this timestamp even when the requested
        # skip ends here. Splitting an advance cannot delay a reward by one tick.
        if (not self.last_stop_reason and getattr(game,'daily_schedule',None)
                and game.player_planner.enabled):
            decision=game.player_planner.decision()
            if decision.get('stop'): self.last_stop_reason=decision['stop']
        self.refresh_visuals()

    def advance_chunk_steps(self, seconds):
        game = self.game
        seconds = int(round(seconds))
        if seconds < 0:
            raise ValueError('Cannot advance negative time.')
        # Calendar fields remain editable by legacy saves and editor tools.
        # They are imported only at an advancement boundary, never another tick.
        for field in ('second','minute','hour','day','month','year'):
            value = getattr(game,field)
            setattr(self.calendar,field,value)
            setattr(game.loc_sys,field,value)
        game.clock = self.calendar
        game.clock.cue, game.clock.bls = game.cue, 0
        # A local journey occupies the planner only until arrival. Splitting at
        # that boundary keeps a large skip equivalent to several small ones.
        occupied = min(seconds, game.loc_sys.trv_r_time) if game.loc_sys.ttt else 0
        completed = []
        if occupied:
            game.clock.get_time_plan([2]*24)
            from aperture import advance
            advance(game,occupied,[2]*24,game.hour+game.minute/MINUTE+game.second/HOUR)
            game.clock.dtime(occupied)
            completed.extend(game.clock.completed_activity)
        decision=getattr(game,'_schedule_decision',None)
        plan=[decision['category']]*24 if decision is not None else game.hours
        game.clock.get_time_plan(plan)
        from aperture import advance
        advance(game,seconds-occupied,plan,game.clock.hour+game.clock.minute/MINUTE+game.clock.second/HOUR)
        (game.second, game.minute, game.hour, game.day, game.month, game.year,
         game.completed_activity) = game.clock.dtime(seconds-occupied)
        game.completed_activity = completed+game.completed_activity
        game.clock.cue = game.cue
        previous_plan=game.loc_sys.dtp
        game.loc_sys.dtp=plan
        try:
            yield from game.loc_sys.time_update_steps(game.second, game.minute, game.hour, game.day,
                                                      game.month, game.year, seconds)
        finally: game.loc_sys.dtp=previous_plan
        from employment import settle
        settle(game)
        game.coins = game.loc_sys.user_coins
        self.refresh_status()
        notice = game.missions.expire()
        if notice:
            game.output.insert('end', notice+'\n')

        self._settled_date = self._date()

    def advance_local_steps(self, nsec=0, nmin=0, nhour=0, nday=0, nmonth=0, nyear=0, pt=0):
        local = self.game.loc_sys
        """Yield between atomic world operations, preserving hourly settlement order."""
        remaining = int(round(pt))
        arrived_any = False
        calendar = (self._world_sync_depth > 0 and
                    getattr(local.caravans,'calendar_enabled',lambda:False)())
        if calendar:
            # A player/editor may request a council on the current committed
            # day between actions. Ordinary world events thereafter are dated
            # in integer days; local work/report events have a separate clock.
            event = local.caravans.next_event()
            if event is not None and event <= local.caravans.day:
                yield from local.caravans.advance_steps(local.caravans.day,sync_all=False)
        while remaining > 0:
            start_clock = local.hour*HOUR+local.minute*MINUTE+local.second
            if local.working or local.renting or local.ttt:
                span = min(remaining, HOUR-start_clock%HOUR)
                if local.ttt:
                    span = min(span, local.trv_r_time)
            elif calendar:
                # Do not scan every route and caravan for each exact local
                # mission event. All world decisions settle at midnight.
                span = min(remaining,DAY-local.economy_time%DAY)
            else:
                event = local.caravans.next_event()
                span = remaining if event is None else min(remaining, max(1, event*DAY-local.economy_time))
            hall = getattr(getattr(getattr(local,'game',None),'missions',None),'hall',None)
            next_local = hall.next_local_event() if hall is not None else None
            batched=(calendar and not(local.working or local.renting or local.ttt) and
                     os.environ.get('CULTIVATION_LOCAL_EVENT_STEPS')!='1')
            if next_local is not None and not batched:
                span = min(span,max(1,next_local-local.economy_time))
            if batched and hall is not None:
                # Exact intraday NPC events precede the following midnight's
                # production, feeding and census. Player boundaries remain.
                until=local.economy_time+span
                if until%DAY==0:until-=1
                keys=hall.due_event_keys(int(local.economy_time//DAY),seconds=until)
                if keys:local.caravans.settle_dependencies(keys)
                yield from hall.advance_local_steps(until)
                if keys:local.caravans.invalidate_settlements(keys)
            wild = getattr(getattr(local,'game',None),'wild',None)
            if wild and not calendar:
                span = min(span,DAY-local.economy_time%DAY)
            local.economy_time += span
            if wild and local.economy_time >= (wild['month']+1)*30*DAY:
                from wilderness import advance
                # Settle monthly territorial changes before midnight production.
                if calendar:
                    local.caravans.settle_dependencies(wild['districts'])
                advance(local.game,int(local.economy_time//(30*DAY)))
                if calendar:
                    local.caravans.invalidate_settlements(wild['districts'])
            if wild and local.economy_time%DAY==0:
                from roaming_masters import visits
                visits(local.game,int(local.economy_time//DAY))
            if calendar:
                day = int(local.economy_time//DAY)
                if day != local.caravans.day:
                    yield from local.caravans.advance_steps(day,sync_all=False)
            else:
                yield from local.caravans.advance_steps(int(local.economy_time//DAY))
            if hall is not None:
                keys = hall.due_event_keys(int(local.economy_time//DAY),seconds=local.economy_time) if calendar else ()
                if keys:
                    local.caravans.settle_dependencies(keys)
                yield from hall.advance_local_steps(local.economy_time)
                if keys:
                    local.caravans.invalidate_settlements(keys)
            # At an hour boundary: village flows, then wages, then lodging.
            # Every caller uses these same boundaries, regardless of skip length.
            keys = self._local_keys() if calendar else ()
            local_transaction = keys and (local.working or local.renting)
            if local_transaction:
                local.caravans.settle_dependencies(keys)
            if local.working:
                local.work(span, local.hour)
            local.rent(span, local.hour)
            if local_transaction:
                local.caravans.invalidate_settlements(keys)
            arrived = local.ttt > 0 and span >= local.trv_r_time
            if local.ttt > 0:
                local.trv_r_time = max(0, local.trv_r_time-span)
            if arrived:
                arrived_any = True
                if local.fmw == 2:
                    local.cur_col, local.cur_plc = local.ch_col, None
                    local.place = local.cur_col
                else:
                    local.cur_col = local.ch_col
                    local.cur_plc = local.ch_plc
                    local.place = local.local_place_name(local.cur_plc)
                local.ttt = 0
                local.working = False
                if calendar:
                    local.caravans.settle_dependencies(self._local_keys())
            clock = (start_clock+span)%DAY
            local.hour, clock = divmod(clock, HOUR)
            local.minute, local.second = divmod(clock, MINUTE)
            remaining -= span
            yield
        local.second, local.minute, local.hour = nsec, nmin, nhour
        local.day, local.month, local.year = nday, nmonth, nyear
        arrived = arrived_any
        # Simulation continues even while the location panel is closed.
        if not hasattr(local, 'canvas') or not local.canvas.winfo_exists():
            return
        local.date.config(text=f'{local.day}.{local.month}.{local.year}')
        local.ddate.config(text=f'{local.hour:02}:{local.minute:02}:{local.second:02}')
        local.pb['value'] = 100 - local.trv_r_time * 100 / local.ttt if local.ttt else 0
        local.location.config(text=f'Location: {local.place}')
        if arrived:
            if local.fmw == 2:
                local.info()
            else:
                from village_missions import parse_place
                if parse_place(local.cur_plc):
                    local.show_local_mission(local.cur_plc)
                else:
                    handler = next((loc['call'] for loc in local.locations if loc['name']==local.cur_plc),None)
                    if handler and not getattr(self.game,'_schedule_decision',None): handler()
            if not local.canvas.winfo_exists():
                local.fmw = None
                return
            local.logger.insert(tk.END, 'You arrived.\n')
            local.fmw = None
        elif local.ttt:
            pass  # Keep services hidden until the queued journey has finished.
        elif local.refresh_local_inspection():
            pass
        elif local._services_visible and local.cur_plc == 'Market Place':
            local.marketplace()
        elif local._services_visible and local.cur_plc == 'Info':
            local.info()
        elif local._services_visible and local.cur_plc in BY_PLACE:
            local.show_office(local.cur_plc)
        elif local._services_visible:
            from village_missions import parse_place
            if parse_place(local.cur_plc): local.show_local_mission(local.cur_plc)
        local.coin.config(text=f'Primeval stones: {local.user_coins}')
        self.refresh_local_view()

