"""Local group standings without allocating one record per five residents.

Untouched groups share score ranges. Only groups that perform assignments have
individual results, so ranking a billion residents still visits cohort ranges.
"""
from bisect import bisect_right

from clan_offices import BY_ROLE
from population import ADULT, YEAR


ROLES = ('leader', 'frontline', 'scout', 'support', 'defense')
POLICIES = ('Balanced', 'Cautious', 'Ambitious')


def demographic_spans(population, kind):
    spans = []
    for cohort in population.cohorts:
        age = max(0,(population.day-cohort.born)//YEAR)
        if age < ADULT or cohort.job in BY_ROLE or cohort.job in ('Child','Retired','Academy student'):
            continue
        if (kind == 'Gu' and cohort.rank > 0 or
                kind == 'Mortal' and cohort.rank == 0 and cohort.job != 'Servant'):
            start, end = cohort.first, cohort.first + cohort.count
            if spans and spans[-1][1] == start:
                spans[-1] = (spans[-1][0], end)
            else:
                spans.append((start, end))
    return spans


def member_roles(members):
    """A captain and complementary duties, using the members' actual Gu/jobs."""
    remaining = list(members)
    roles = {}
    if not remaining:
        return roles
    leader = max(remaining, key=lambda p:(p['rank'],p['age'],-p['serial']))
    roles[str(leader['serial'])] = 'leader'; remaining.remove(leader)
    def has_slot(person, slot):
        return any(w.get('slot') == slot and not w.get('hungry') for w in person.get('gu',[]))
    def take(role, key):
        if remaining:
            person = max(remaining,key=key)
            roles[str(person['serial'])] = role; remaining.remove(person)
    take('frontline',lambda p:(p['job'] == 'Gu guard',p['rank'],-p['serial']))
    take('scout',lambda p:(has_slot(p,2),p['age'],-p['serial']))
    take('support',lambda p:(p['job'] in ('Gu farmer','Resource keeper','Gu artisan'),p['rank'],-p['serial']))
    take('defense',lambda p:(has_slot(p,1),p['rank'],-p['serial']))
    return roles


def base_score(members):
    if not members:
        return 0
    # Cultivation dominates the local standing. Experience and a complete group
    # distinguish groups at the same rank; recorded service can overtake peers.
    return max(p['rank'] for p in members)*100 + len(members)*10 + min(30,sum(max(0,p['age']-ADULT) for p in members)//max(1,len(members)*3))


def service_score(record):
    return min(1000,record.get('merit',0)) + record.get('completed',0)*8 - record.get('failed',0)*12


class StandingIndex:
    """Descending score spans, with exact local positions and O(cohorts) space."""
    def __init__(self, roster, records, overrides=None):
        self.roster = roster
        overrides = overrides or {}
        points = set()
        for bucket in overrides: points.update((bucket,bucket+1))
        for cohort in roster.population.cohorts:
            first, end = cohort.first, cohort.first + cohort.count
            points.update((first//5,first//5+1,(end-1)//5,(end-1)//5+1))
        gu = getattr(roster.population,'gu',None)
        if gu and roster.kind == 'Gu':
            for band in gu.primary:
                first, end = band['first'], band['first']+band['count']
                points.update((first//5,first//5+1,(end-1)//5,(end-1)//5+1))
        for ident in records:
            try:
                kind, raw = ident.split(':'); bucket = int(raw)
                if kind == roster.kind: points.update((bucket,bucket+1))
            except (ValueError,AttributeError):
                continue
        points = sorted(points)
        spans = []
        for first,last in roster.intervals:
            cuts = [first]+points[bisect_right(points,first):bisect_right(points,last)]+[last+1]
            for start,end in zip(cuts,cuts[1:]):
                if start >= end: continue
                members = roster.score_members(start)
                if not members: continue
                score = base_score(overrides.get(start,members))+service_score(records.get(f'{roster.kind}:{start}',{}))
                spans.append((score,start,end))
        self.spans = sorted(spans,key=lambda s:(-s[0],s[1]))
        self.ends = []; count = 0
        for score,start,end in self.spans:
            count += end-start; self.ends.append(count)
        self.total = count

    def position(self, bucket):
        before = 0
        for score,start,end in self.spans:
            if start <= bucket < end:
                return before + bucket-start + 1
            before += end-start
        return None

    def page(self, offset=0, limit=40):
        if type(offset) is not int or offset < 0 or not 1 <= limit <= 100:
            raise ValueError('Invalid group page.')
        rows = []; index = bisect_right(self.ends,offset)
        while index < len(self.spans) and len(rows) < limit:
            score,first,end = self.spans[index]
            prior = self.ends[index-1] if index else 0
            start = first+max(0,offset-prior)
            for bucket in range(start,min(end,start+limit-len(rows))):
                row = self.roster.group(bucket)
                row.update(score=score,position=prior+bucket-first+1)
                rows.append(row)
            offset = self.ends[index]; index += 1
        return rows
