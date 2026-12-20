"""Game-facing entry points for the one character planner."""
from simulation_time import time_action


class DailyPlanner:
    @property
    def player_planner(self):
        from player_schedule import PlayerSchedule
        if '_player_planner' not in self.__dict__: self._player_planner=PlayerSchedule(self)
        return self._player_planner

    def _sync_plan_totals(self):
        self.dct,self.dwt,free,sleep,self.dea=(self.hours.count(i) for i in range(5))
        self.btc=120/self.dwt if self.dwt else 0
        self.dft,self.dsn=2-free,6-sleep
        self.loc_sys.dtp=self.hours

    @time_action
    def time_manager(self):
        from daily_plan_ui import DailyPlanPanel
        if self.display_settings.pause_on_menus:self.cancel_time_advance()
        self.player_planner.enable()
        parent=self.open_overlay('SCHEDULE',scroll=True)
        self.time_manager_overlay=self.overlay
        self.daily_plan_view=DailyPlanPanel(parent,self)
        self.daily_plan_view.pack(fill='both',expand=True)

    @time_action
    def plan_action(self, op, args=None, *, place=None, when='now', label=None):
        message=self.player_planner.queue(op,args,place=place,when=when,label=label)
        if op=='visit' and when=='now' and not self.loc_sys.ttt:
            from field_combat import active
            if not active(self):self.player_planner.decision()
        if getattr(self,'output',None) is not None: self.output.insert('end',message+'\n')
        return message

    def close_time_manager(self):
        view=getattr(self,'daily_plan_view',None)
        if view is not None: return view.apply(close=True)
