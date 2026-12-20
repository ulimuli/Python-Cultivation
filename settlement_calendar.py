"""Per-settlement economic deadlines over the shared world calendar.

The callbacks own the economic rules and complete ledger transactions. This
index only selects which settlements need work, and always settles a requested
trade dependency or final readout before returning. It never changes world time.
"""
from simulation_schedule import DueQueue


def _day(value):
    if type(value) is not int or value < 0:
        raise ValueError('Settlement calendar dates must be non-negative integer days.')
    return value


class SettlementCalendar:
    """One current economic deadline per initialized settlement.

    ``settle_steps(key, day)`` must finish all of that settlement's population,
    market, resident Gu and shop ledgers at ``day``. It may yield between atomic
    ledger units or return None. ``next_due(key, after_day)`` returns the first
    subsequent date requiring an economic decision, or None for a dormant ledger.

    External transfers must call settle_keys_steps *before* changing assets and
    invalidate the affected keys afterwards. New/removed settlements require an
    explicit rebuild; registry dictionaries are not rescanned on every event.
    """
    def __init__(self, network, settle_steps=None, next_due=None):
        self.network = network
        self._settle_steps = (settle_steps if settle_steps is not None else
                              network._settle_market_steps)
        self._next_due = (next_due if next_due is not None else
                          network._settlement_next_event)
        self._queue = DueQueue()
        self._deadlines = {}
        self._scheduled_after = {}
        self._dirty = {}
        self._keys = ()
        self._known = set()
        from settlement_workers import SettlementWorkers
        self.workers=SettlementWorkers(self)
        self.rebuild()

    def rebuild(self, keys=None):
        """Re-index authoritative current dates without advancing any ledger."""
        keys = self.network.assignments if keys is None else keys
        self._keys = tuple(sorted(set(keys)))
        self._known = set(self._keys)
        self._queue.reset()
        self._deadlines.clear()
        self._scheduled_after.clear()
        self._dirty.clear()
        for key in self._keys:
            self._schedule(key, self._last_day(key))

    def _last_day(self, key):
        return _day(self.network.market(key).last_day)

    def _schedule(self, key, after_day, wake=None):
        due = self._next_due(key, after_day)
        self._publish(key,after_day,due,wake)

    def _publish(self,key,after_day,due,wake=None):
        if due is not None:
            due = _day(due)
            if due <= after_day:
                raise RuntimeError('A settlement deadline did not advance beyond its committed day.')
        if wake is not None:
            wake = max(after_day+1, _day(wake))
            due = wake if due is None else min(due, wake)
        self._deadlines[key] = due
        self._scheduled_after[key] = after_day
        if due is None:
            self._queue.discard(key)
        else:
            self._queue.schedule(key, due)
        self._dirty.pop(key, None)

    def invalidate(self, key, at_day=None):
        """Invalidate after a transfer; coalesce edits until the next read."""
        if key not in self._known:
            raise KeyError('Register the settlement with rebuild() before invalidating it.')
        if at_day is not None:
            at_day = _day(at_day)
        previous = self._dirty.get(key)
        self._dirty[key] = (at_day if previous is None else previous if at_day is None
                            else min(previous, at_day))

    def _flush_invalidations(self, keys=None):
        for key in tuple(self._dirty) if keys is None else keys:
            if key in self._dirty:
                self._schedule(key, self._last_day(key), self._dirty[key])

    def next_event(self):
        self._flush_invalidations()
        event = self._queue.peek()
        return event[0] if event is not None else None

    def deadline_for(self, key, after_day):
        """Reuse the unchanged intrinsic boundary already used by the queue."""
        self._flush_invalidations((key,))
        if self._scheduled_after.get(key) == after_day:
            return self._deadlines[key]
        return self._next_due(key, after_day)

    def _settle_one_steps(self, key, day):
        previous = self._last_day(key)
        if day < previous:
            raise ValueError('Cannot move a settlement ledger backwards in time.')
        try:
            if day == previous:
                # A retry may follow a completed ledger whose rescheduling failed.
                self._schedule(key, day)
                return
            steps = self._settle_steps(key, day)
            if steps is not None:
                yield from steps
            if self._last_day(key) != day:
                raise RuntimeError('A settlement transaction did not finish at its requested day.')
            self._schedule(key, day)
            if steps is None:
                yield None
        except BaseException:
            # A cancelled/failed transaction remains visible for retry. The
            # owning callback is responsible for atomic financial mutations.
            self._deadlines[key] = day
            self._queue.schedule(key, day)
            raise

    def advance_due_steps(self, target_day):
        """Settle only economic keys whose current deadlines have arrived."""
        target_day = _day(target_day)
        while self.next_event() is not None and (event := self._queue.peek())[0] <= target_day:
            day, key = self._queue.pop()
            rows=[(key,day)]
            while (event:=self._queue.peek()) is not None and event[0]==day:
                _,key=self._queue.pop();rows.append((key,day))
            if self.workers.enabled(len(rows)):
                yield from self.workers.settle_steps(rows)
            else:
                for key,day in rows:yield from self._settle_one_steps(key, day)

    def _catch_key_steps(self, key, day):
        if key not in self._known:
            raise KeyError('Register the settlement with rebuild() before settling it.')
        previous = self._last_day(key)
        if day < previous:
            raise ValueError('Cannot move a settlement ledger backwards in time.')
        if day == previous:
            return
        self._flush_invalidations((key,))
        # Preserve that key's intervening intrinsic boundaries even when a
        # caravan requests it before the world loop has reached the same date.
        while (due := self._deadlines[key]) is not None and due < day:
            yield from self._settle_one_steps(key, due)
        yield from self._settle_one_steps(key, day)

    def settle_keys_steps(self, keys, day):
        """Catch up just the dependency set needed for a trade or local event."""
        day = _day(day)
        keys=sorted(set(keys))
        if self.workers.enabled(len(keys)):
            if any(self._last_day(key)>day for key in keys):raise ValueError('Cannot move a settlement ledger backwards in time.')
            rows=[(key,day) for key in keys if self._last_day(key)<day]
            self._flush_invalidations([key for key,_ in rows])
            if rows:
                yield from self.workers.settle_steps(rows)
            return
        for key in keys:
            yield from self._catch_key_steps(key, day)

    def sync_all_steps(self, day):
        """Complete every settlement at the requested final date, inside timing."""
        day = _day(day)
        yield from self.settle_keys_steps(self._keys,day)

    def advance_due(self, day):
        for _ in self.advance_due_steps(day):
            pass

    def settle_keys(self, keys, day):
        for _ in self.settle_keys_steps(keys, day):
            pass

    def sync_all(self, day):
        for _ in self.sync_all_steps(day):
            pass
