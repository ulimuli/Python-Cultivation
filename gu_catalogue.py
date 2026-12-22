"""Compact editable Gu definitions, expanded with shared mechanical defaults."""
import copy
import json
import math
from functools import lru_cache
from pathlib import Path
from sys import intern

CATALOGUE_PATH = Path(__file__).with_name('gu_catalogue.json')


class CatalogueError(ValueError):
    pass


def check(data):
    from economy import GROUPS, RARITIES
    def num(value, lo, hi):
        assert type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi
    def integer(value, lo, hi):
        assert type(value) is int and lo <= value <= hi
    def records(rows):
        assert isinstance(rows, list) and len(rows) <= 10000
        result = {}
        for row in rows:
            ident = row['id']
            assert isinstance(ident, str) and 0 < len(ident) <= 80 and ident.isascii()
            assert all(c.islower() or c.isdigit() or c == '_' for c in ident) and ident not in result
            assert isinstance(row['name'], str) and 0 < len(row['name']) <= 120
            result[ident] = copy.deepcopy(row)
        return result
    try:
        assert data['schema_version'] == 4
        defaults = data['defaults']
        rows = copy.deepcopy(data['worms'])
        local = data.get('local_gu')
        if local:
            assert isinstance(local['ranks'], list) and len(set(local['ranks'])) == len(local['ranks'])
            num(local['combat_buff'], .1, 10000)
            rarities = local.get('rarities', ['Common'])
            assert isinstance(rarities,list) and len(set(rarities)) == len(rarities) and rarities
            assert all(rarity in RARITIES for rarity in rarities)
            for rank in local['ranks']:
                integer(rank, 1, 3)
                for path in GROUPS:
                    slug = path.removesuffix(' path').lower().replace(' ', '_')
                    for rarity in rarities:
                        suffix = '' if rarity == 'Common' else '_'+rarity.lower()
                        rows.append(dict(id=f'local_{slug}_{rank}{suffix}', name=f'{path.removesuffix(" path")} Battle Gu',
                                         path=path, rank=rank, rarity=rarity,
                                         combat_buff=local['combat_buff']*4**(rank-1)*(1+.25*RARITIES.index(rarity))))
        worms = records(rows)
        assert worms
        for row in worms.values():
            integer(row['rank'], 1, 5)
            assert row['path'] in GROUPS and row.get('rarity', 'Common') in RARITIES
            row.setdefault('rarity', 'Common')
            assert ('combat_buff' in row) != ('combat_multiplier' in row)
            kind = 'buff' if 'combat_buff' in row else 'multiplier'
            power = row['combat_'+kind]
            num(power, .1 if kind == 'buff' else 1, 10000 if kind == 'buff' else 10)
            row.setdefault('slot', 'attack' if kind == 'buff' else 'support')
            assert row['slot'] in ('attack', 'defense', 'support')
            row['use'] = dict(kind=kind, power=power, essence=row.get('essence', defaults['essence']), hours=0)
            num(row['use']['essence'], .1, 100)
            row['role'] = row['slot'].title()
            row['feeding'] = dict(amount=1, interval_hours=row.get('feed_hours', defaults['feed_hours']),
                                  grace_hours=row.get('grace_hours', defaults['grace_hours']))
            for value in ('interval_hours', 'grace_hours'):
                num(row['feeding'][value], 1, 876000)
            row['refinement'] = dict(defaults['refinement'], **row.get('refinement', {}))
            num(row['refinement']['essence'], .1, 100)
            num(row['refinement']['progress'], .1, 100)
            num(row['refinement']['decay_per_hour'], 0, 100)
            price = row.get('price', defaults['price']*5**(row['rank']-1)*(1, 3, 8)[RARITIES.index(row['rarity'])])
            integer(price, 1, 10**9)
            row['market'] = dict(price=price)
            row['upgrade'] = dict(defaults['upgrade'], **row.get('upgrade', {}))
            upgrade = row['upgrade']
            integer(upgrade['amount'], 1, 1000); integer(upgrade['stones'], 1, 10**6)
            num(upgrade['essence'], .1, 100); num(upgrade['hours'], .1, 48)
            integer(upgrade['success_percent'], 1, 99)
        recipes = records(data.get('recipes', []))
        for row in recipes.values():
            assert row['output'] in worms and isinstance(row['worms'], dict) and row['worms']
            output = worms[row['output']]
            for ident, count in row['worms'].items():
                assert ident in worms and worms[ident]['rank'] == output['rank']-1
                integer(count, 1, 10)
            row.setdefault('resources', [dict(path=output['path'], rank=output['rank'], rarity=output['rarity'], amount=1)])
            assert isinstance(row['resources'], list) and row['resources']
            for material in row['resources']:
                assert all(material[k] == output[k] for k in ('path', 'rank', 'rarity'))
                integer(material['amount'], 1, 1000)
            terms = dict(defaults['upgrade'], **{k:v for k,v in row.items() if k in defaults['upgrade']})
            row.update({k:v for k,v in terms.items() if k != 'amount'})
            integer(row['stones'], 1, 10**9); num(row['essence'], .1, 100)
            num(row['hours'], .1, 48); integer(row['success_percent'], 1, 99)
        templates = records(data['resident_templates'])
        assert set(templates) == {'attack', 'work', 'defense', 'movement'}
        for row in templates.values():
            row['amount'] = 1
            integer(row['interval_hours'], 1, 876000); integer(row['grace_hours'], 1, 876000)
        return dict(worms=worms, recipes=recipes, resident_templates=templates)
    except (KeyError, TypeError, AssertionError, ValueError) as exc:
        raise CatalogueError('Invalid Gu catalogue: check IDs, paths, effects and positive numeric values.') from exc


# Temporary patterns have stable family IDs. Rank lives on each owned Gu,
# exactly as it does for upgrades of named Gu. They never enter village pools.
PATTERNS = dict(moon='Attack',needle='Needle',dart='Dart',blade='Blade',lance='Lance',
                close='Melee',bite='Bite',bind='Bind',blast='Blast',charge='Charge',
                stealth='Ambush',pulse='Pulse',jade='Defense',skin='Skin',wall='Wall',
                guard='Guard',ward='Ward',focus='Focus',train='Training',convert='Cultivation',
                heal='Healing',sense='Reconnaissance',hide='Concealment',step='Movement',
                sprint='Sprint',link='Enhancement')


def patterns(raw):
    from economy import GROUPS
    from stat_registry import ATTACKS
    rows=[]
    for path in GROUPS:
        title=path.removesuffix(' path')
        for style,label in PATTERNS.items():
            ident='pattern_'+title.lower().replace(' ','_')+'_'+style
            slot='attack' if style in ATTACKS else 'defense' if style in ('jade','skin','wall','guard','ward') else 'support'
            effect=dict(combat_multiplier=1.25 if style=='link' else 1) if slot=='support' else dict(combat_buff=75)
            rows.append(dict(id=ident,name=f'{title} {label} Gu',rank=1,slot=slot,feed_hours=12,
                             path=path,
                             affinity=path,pattern=style,**effect))
    return check(dict(raw,worms=rows,local_gu=None,recipes=[]))['worms']


@lru_cache(maxsize=1)
def catalogue():
    try:
        raw=json.loads(CATALOGUE_PATH.read_text(encoding='utf-8'))
        data=check(raw)
        # Only the finite, validated mechanical catalogue is interned. Shared
        # definition IDs are used by every village; generated character and
        # settlement names remain ordinary reclaimable strings.
        for field in ('worms','recipes','resident_templates'):
            canonical={}
            for ident,row in data[field].items():
                key=intern(ident);row['id']=key;canonical[key]=row
                for name in ('path','rarity','slot','role'):
                    if name in row:row[name]=intern(row[name])
            data[field]=canonical
        data['patterns']=patterns(raw)
        assert data['patterns'].keys().isdisjoint(data['worms'])
        data['definitions']=data['worms'] | data['patterns']
        return data
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogueError(f'Cannot read {CATALOGUE_PATH.name}: {exc}') from exc
