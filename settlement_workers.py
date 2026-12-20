"""Disjoint settlement owners behind deterministic world-event barriers.

Only a free-threaded runtime can enable Python worker threads. Trade, mission
outcomes, queue publication and the player remain on the coordinator.
Every worker finishes all ledgers for its exclusive keys before publication.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event,Lock


def available():
    return callable(getattr(sys,'_is_gil_enabled',None)) and not sys._is_gil_enabled()


class SettlementWorkers:
    def __init__(self,calendar):
        self.calendar=calendar;self.pool=None
        requested=os.environ.get('CULTIVATION_SIM_WORKERS','auto')
        self.count=min(8,max(1,(os.cpu_count() or 1)-2)) if requested=='auto' else max(1,min(32,int(requested)))
        if not available():self.count=1
        self.batches=0;self.settlements=0

    def enabled(self,size,*,minimum=None):return self.count>1 and size>=(max(12,self.count) if minimum is None else minimum)

    def _run(self,rows):
        callback=self.calendar._settle_steps
        result=[]
        for key,day in rows:
            steps=callback(key,day)
            if steps is not None:
                for _ in steps:pass
            if self.calendar._last_day(key)!=day:raise RuntimeError('Worker did not finish its settlement.')
            result.append((key,day,self.calendar._next_due(key,day)))
        return result

    def settle_steps(self,rows):
        try:
            deadlines=yield from self.execute_steps(rows,self._run)
        except BaseException:
            for key,day in rows:
                self.calendar._deadlines[key]=day;self.calendar._queue.schedule(key,day)
            raise
        for key,day,due in sorted(deadlines):self.calendar._publish(key,day,due)
        self.batches+=1;self.settlements+=len(rows)
        yield None

    def execute_steps(self,rows,callback,*,chunk=4):
        if self.pool is None:self.pool=ThreadPoolExecutor(self.count,thread_name_prefix='settlement')
        # Interleave keys so the very large city populations do not all land in
        # one worker. Each key is owned by exactly one transaction in the batch.
        width=min(self.count,max(1,(len(rows)+chunk-1)//chunk))
        futures=[self.pool.submit(callback,rows[i::width]) for i in range(width)]
        done=Event();lock=Lock();remaining=len(futures)
        def completed(future):
            nonlocal remaining
            with lock:
                remaining-=1
                if not remaining:done.set()
        for future in futures:future.add_done_callback(completed)
        try:
            while not done.wait(.001):yield None
        finally:
            # Never expose a partial batch on cancellation or worker failure.
            # Existing running transactions finish before an error propagates.
            errors=[];deadlines=[]
            for future in futures:
                try:deadlines.extend(future.result())
                except BaseException as error:errors.append(error)
            if errors:
                raise errors[0]
        return deadlines

    def close(self):
        if self.pool is not None:self.pool.shutdown(wait=True,cancel_futures=False);self.pool=None
