"""Shared calendar intervals and a bounded queue of derived due events.

The game calendar has thirty-day months and 360-day years. Queue entries are
runtime indexes; the owning ledgers retain the authoritative saved timestamps.
"""
import heapq


SECOND = 1
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE
DAY = 24 * HOUR
WEEK_DAYS = 7
FORTNIGHT_DAYS = 14
MONTH_DAYS = 30
YEAR_DAYS = 360
WEEK = WEEK_DAYS * DAY
FORTNIGHT = FORTNIGHT_DAYS * DAY
MONTH = MONTH_DAYS * DAY
YEAR = YEAR_DAYS * DAY


class DueQueue:
    """One current deadline per stable string key, ordered by time then key.

    Rescheduling leaves stale heap entries until the head reaches them. Periodic
    compaction bounds storage even when a deadline changes repeatedly before it
    becomes due. No callbacks or world state are retained by the queue.
    """
    def __init__(self, entries=()):
        self.reset(entries)

    def reset(self, entries=()):
        self._due = dict(entries)
        self._heap = [(at, key) for key, at in self._due.items()]
        heapq.heapify(self._heap)

    def schedule(self, key, at):
        if self._due.get(key) == at:
            return
        self._due[key] = at
        heapq.heappush(self._heap, (at, key))
        self._compact()

    def discard(self, key):
        self._due.pop(key, None)
        self._compact()

    def _compact(self):
        if len(self._heap) > 2 * len(self._due) + 64:
            self._heap = [(at, key) for key, at in self._due.items()]
            heapq.heapify(self._heap)

    def peek(self):
        while self._heap:
            at, key = self._heap[0]
            if self._due.get(key) == at:
                return at, key
            heapq.heappop(self._heap)
        return None

    def pop(self):
        event = self.peek()
        if event is not None:
            at, key = heapq.heappop(self._heap)
            del self._due[key]
            return at, key
        return None
