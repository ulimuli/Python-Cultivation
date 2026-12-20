"""Calendar and hourly activities without per-second simulation loops."""
from simulation_schedule import MINUTE, HOUR, DAY, MONTH_DAYS, YEAR_DAYS

class Timming:
    def __init__(self, dct, bls, cue, second, minute, hour, day, month, year, time_plan):
        self.dct, self.bls, self.cue = dct, bls, cue
        self.second, self.minute, self.hour = second, minute, hour
        self.day, self.month, self.year = day, month, year
        self.get_time_plan(time_plan)
        self.schedule = []
        self.completed_activity = []
        self.current_activity = None

    def get_time_plan(self, time_plan):
        if len(time_plan) != 24 or any(h not in range(-1, 5) for h in time_plan):
            raise ValueError('A daily plan must contain 24 activity categories.')
        self.time_plan = list(time_plan)

    def scheduler(self, tp, newtask=None):
        if tp is None:
            if newtask is not None:
                self.schedule.append(dict(newtask))
                self.schedule.sort(key=lambda task: task['priority'])
            return
        for offset in range(tp):
            if not self.schedule:
                break
            category = self.time_plan[(self.hour + offset) % 24]
            task = next((s for s in self.schedule if s['category'] == category), None)
            if task is None or task['duration'] is True:
                continue
            task['duration'] -= 1
            if task['duration'] <= 0:
                self.completed_activity.append(task)
                self.schedule.remove(task)

    def _advance(self, seconds):
        if seconds < 0:
            raise ValueError('Cannot advance negative time.')
        seconds = int(round(seconds))
        start = self.hour * HOUR + self.minute * MINUTE + self.second
        end = start + seconds
        def cultivated_until(value):
            days, remainder = divmod(value, DAY)
            total = days * self.time_plan.count(0) * HOUR
            for hour, category in enumerate(self.time_plan):
                if category == 0:
                    total += max(0, min(HOUR, remainder - hour * HOUR))
            return total
        self.cue += (cultivated_until(end) - cultivated_until(start)) * self.bls / (HOUR*100)
        self.completed_activity = []
        self.scheduler(end // HOUR - start // HOUR)
        days, clock = divmod(end, DAY)
        self.hour, clock = divmod(clock, HOUR)
        self.minute, self.second = divmod(clock, MINUTE)
        date = self.year * YEAR_DAYS + (self.month - 1) * MONTH_DAYS + self.day - 1 + days
        self.year, date = divmod(date, YEAR_DAYS)
        month, day = divmod(date, MONTH_DAYS)
        self.month, self.day = month + 1, day + 1

    def dtime(self, seconds):
        self._advance(seconds)
        return self.second, self.minute, self.hour, self.day, self.month, self.year, self.completed_activity

    def time(self, days=0):
        self._advance(days * DAY)
        return self.day, self.month, self.year, self.cue, 0 not in self.time_plan, self.completed_activity
