"""Compact disk rows; the game's canonical save dictionaries stay unchanged.

Cohorts, resident careers and Gu bands use positional rows. A shared
symbol table avoids repeating their job, path and template names. Encoding
visits the existing snapshot and creates one row at a time; decoding replaces
those rows in place before the usual save validator inspects the world.
"""
import json


FORMAT_MARKER = '__cultivation_disk__'
CODEC_VERSION = 2
CANONICAL_VERSION = 22
MAX_ROWS = 100_000
MAX_TOTAL_ROWS = 12_000_000
MAX_SETTLEMENTS = 100_000
MAX_SYMBOLS = 4096
COHORT_FIELDS = ('first','count','born','status','job','rank','mortality')
BAND_FIELDS = ('first','count','slot','template','path','rank','rarity',
               'next_feed','missed_since','dead','generation')
CAREER_FIELDS = ('serial','aptitude','level','motive','cue','at','hurt','completed',
                 'failed','earned','merit','spent','role','cargo','sales','return_at',
                 'wallet','rations','private','feed','next_meal','refined','trip','home_at','retired')
COHORT_SYMBOLS = (3,4)
BAND_SYMBOLS = (3,4,6)
COHORT_KEYS = frozenset(COHORT_FIELDS)
BAND_KEYS = frozenset(BAND_FIELDS)


class SaveCodecError(ValueError):
    pass


def _error():
    raise SaveCodecError('This compact save is damaged or uses an unsupported format.')


def _entries(state, checkpoint=None):
    if not isinstance(state,dict) or FORMAT_MARKER in state or type(state.get('version')) is not int or state['version'] != CANONICAL_VERSION:
        _error()
    tiles = state.get('tribes')
    if not isinstance(tiles,list) or len(tiles) > MAX_SETTLEMENTS:
        _error()
    total = 0
    for tile in tiles:
        if checkpoint: checkpoint()
        if not isinstance(tile,dict) or not isinstance(tile.get('entries'),list) or not 1 <= len(tile['entries']) <= 4:
            _error()
        for entry in tile['entries']:
            if not isinstance(entry,dict) or not isinstance(entry.get('population'),dict) or not isinstance(entry.get('market'),dict):
                _error()
            population = entry['population']; resident_gu = entry['market'].get('resident_gu')
            if not isinstance(resident_gu,dict): _error()
            for owner, field in ((population,'cohorts'),(resident_gu,'bands')):
                rows = owner.get(field)
                if not isinstance(rows,list) or len(rows) > MAX_ROWS: _error()
                total += len(rows)
                if total > MAX_TOTAL_ROWS: _error()
            yield population,resident_gu


class _Rows(list):
    """JSONEncoder's Python iterator consumes these without a village copy."""
    def __init__(self, source, transform):
        self.source, self.transform = source, transform

    def __len__(self): return len(self.source)

    def __iter__(self):
        for value in self.source:
            yield self.transform(value)


class _View:
    __slots__ = ('value','kind')

    def __init__(self, value, kind): self.value,self.kind = value,kind


def _pack(row, fields, coded, symbols):
    keys = COHORT_KEYS if fields is COHORT_FIELDS else BAND_KEYS
    if not isinstance(row,dict) or row.keys() != keys: _error()
    values = [row[field] for field in fields]
    for index in coded:
        try: values[index] = symbols[values[index]]
        except (KeyError,TypeError): _error()
    return values


def _career(pair):
    key,row = pair
    if not isinstance(row,dict) or row.keys()!=set(CAREER_FIELDS)|{'sea'}: _error()
    sea = row['sea']
    if (str(row['serial'])!=key or sea.keys()!={'awakened','essence','reserves'}
            or sea['awakened'] is not True):
        _error()
    return [row[k] for k in CAREER_FIELDS]+[sea['essence'],sea['reserves']]


def _expand_careers(rows):
    if not isinstance(rows,list) or len(rows)>MAX_TOTAL_ROWS: _error()
    result = {}
    for values in rows:
        if not isinstance(values,list) or len(values)!=len(CAREER_FIELDS)+2: _error()
        row = dict(zip(CAREER_FIELDS,values))
        if type(row['serial']) is not int: _error()
        key = str(row['serial'])
        if key in result: _error()
        row['sea'] = dict(awakened=True,essence=values[-2],reserves=values[-1])
        result[key] = row
    return result


class _Encoder(json.JSONEncoder):
    def __init__(self, symbols):
        super().__init__(ensure_ascii=False,allow_nan=False,separators=(',',':'))
        self.symbols = symbols

    def default(self, obj):
        if not isinstance(obj,_View): return super().default(obj)
        value,kind = obj.value,obj.kind
        result = dict(value)
        if kind == 'state':
            result['tribes'] = _Rows(value['tribes'],lambda tile:_View(tile,'tile'))
        elif kind == 'tile':
            result['entries'] = _Rows(value['entries'],lambda entry:_View(entry,'entry'))
        elif kind == 'entry':
            result['population'] = _View(value['population'],'population')
            result['market'] = _View(value['market'],'market')
        elif kind == 'population':
            if 'cultivators' in value:
                result['cultivators'] = _Rows(value['cultivators'].items(),_career)
            result['cohorts'] = _Rows(value['cohorts'],lambda row:_pack(row,COHORT_FIELDS,COHORT_SYMBOLS,self.symbols))
        elif kind == 'market':
            result['resident_gu'] = _View(value['resident_gu'],'resident_gu')
        elif kind == 'resident_gu':
            result['bands'] = _Rows(value['bands'],lambda row:_pack(row,BAND_FIELDS,BAND_SYMBOLS,self.symbols))
        else: _error()
        return result


def compact_chunks(state, chunk_size=65536, max_bytes=512_000_000):
    """Yield bounded UTF-8 chunks without copying or modifying the snapshot."""
    if type(chunk_size) is not int or chunk_size < 1 or type(max_bytes) is not int or max_bytes < 1:
        raise ValueError('Invalid compact save encoding limits.')
    symbols = set()
    for population,gu in _entries(state):
        for rows,fields,coded in ((population['cohorts'],COHORT_FIELDS,COHORT_SYMBOLS),
                                  (gu['bands'],BAND_FIELDS,BAND_SYMBOLS)):
            for row in rows:
                keys = COHORT_KEYS if fields is COHORT_FIELDS else BAND_KEYS
                if not isinstance(row,dict) or row.keys() != keys: _error()
                for index in coded:
                    value = row[fields[index]]
                    if not isinstance(value,str) or not 1 <= len(value) <= 256: _error()
                    symbols.add(value)
                    if len(symbols) > MAX_SYMBOLS: _error()
    names = sorted(symbols)
    encoder = _Encoder({name:index for index,name in enumerate(names)})
    envelope = {FORMAT_MARKER:CODEC_VERSION,'symbols':names,'state':_View(state,'state')}
    pending = bytearray(); size = 0
    # Explicitly avoid the C one-shot encoder, which cannot iterate _Rows.
    for part in encoder.iterencode(envelope,_one_shot=False):
        encoded = part.encode('utf-8'); size += len(encoded)
        if size > max_bytes:
            raise SaveCodecError('This world exceeds the decoded save limit. The previous save is unchanged.')
        pending.extend(encoded)
        if len(pending) >= chunk_size:
            yield bytes(pending); pending.clear()
    if pending: yield bytes(pending)


def _integer(value, lo=0, hi=10**30):
    if type(value) is not int or not lo <= value <= hi: _error()


def _unpack(row, fields, coded, symbols):
    if not isinstance(row,list) or len(row) != len(fields): _error()
    for index in coded:
        _integer(row[index],0,len(symbols)-1)
    if fields is COHORT_FIELDS:
        _integer(row[0]); _integer(row[1],1); _integer(row[2],-36_000)
        _integer(row[5],0,5); _integer(row[6],0,999)
    else:
        _integer(row[0]); _integer(row[1],1); _integer(row[2],0,2)
        _integer(row[5],1,3); _integer(row[7],1); _integer(row[10])
        if row[8] is not None: _integer(row[8])
        if type(row[9]) is not bool: _error()
    # Reuse the symbol strings, rather than allocating repeated names per row.
    return {field:(symbols[row[index]] if index in coded else row[index])
            for index,field in enumerate(fields)}


def decode_disk(data, *, checkpoint=None):
    """Expand our marked disk format; return legacy canonical JSON untouched.

    This is a structural decoder, not a replacement for saves.validate. Do not
    attach its output to a running world until the canonical validator succeeds.
    """
    if not isinstance(data,dict) or FORMAT_MARKER not in data: return data
    if set(data) != {FORMAT_MARKER,'symbols','state'} or type(data[FORMAT_MARKER]) is not int or data[FORMAT_MARKER] != CODEC_VERSION:
        _error()
    symbols = data['symbols']
    if (not isinstance(symbols,list) or len(symbols) > MAX_SYMBOLS or
            any(not isinstance(value,str) or not 1 <= len(value) <= 256 for value in symbols) or
            len(set(symbols)) != len(symbols)):
        _error()
    state = data['state']
    for population,gu in _entries(state,checkpoint):
        if 'cultivators' in population:
            population['cultivators'] = _expand_careers(population['cultivators'])
        for rows,fields,coded in ((population['cohorts'],COHORT_FIELDS,COHORT_SYMBOLS),
                                  (gu['bands'],BAND_FIELDS,BAND_SYMBOLS)):
            for index,row in enumerate(rows):
                rows[index] = _unpack(row,fields,coded,symbols)
    return state
