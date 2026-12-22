"""A complete, globally sortable registry with a bounded Tk viewport.

Shared-field sorting works on cohort ranges. Name sorting scans identities on
demand; large registries use a cancellable disk index rather than N Tk objects.
"""
from bisect import bisect_right
import sqlite3
import tempfile
import threading
import tkinter as tk
from tkinter import ttk

from naming import full_name, given_name, personal_name, stable_number
from population import YEAR

COLUMNS = ('id', 'name', 'age', 'gender', 'status', 'rank', 'job')


class NameIndex:
    def __init__(self, population):
        self.ready = threading.Event()
        self.cancel = threading.Event()
        self.lock = threading.Lock()
        self.connection = None
        self.error = None
        self.progress = 0
        self.total = population.total
        self.seed, self.surname = population.seed, population.identity['surname']
        self.named = dict(population.named)
        self.ranges = [(c.first, c.count, c.status) for c in population.cohorts]
        self.thread = threading.Thread(target=self._build, daemon=True)
        self.thread.start()

    def _build(self):
        connection = None
        directory = None
        try:
            directory = tempfile.TemporaryDirectory(prefix='cultivation-names-')
            connection = sqlite3.connect(directory.name + '/names.sqlite', check_same_thread=False)
            connection.execute('PRAGMA cache_size=-4096')
            connection.execute('PRAGMA temp_store=FILE')
            connection.set_progress_handler(lambda: int(self.cancel.is_set()), 10000)
            connection.execute('CREATE TABLE names (name TEXT, serial TEXT)')
            batch = []
            for first, count, status in self.ranges:
                for serial in range(first, first + count):
                    if self.cancel.is_set():
                        return
                    name = self.named.get(str(serial))
                    if name is None:
                        key = stable_number(f'{self.seed}:{serial}')
                        name = full_name(self.surname, given_name(key)) if status == 'Clansman' else personal_name(key)
                    batch.append((name.casefold(), f'{serial:032d}'))
                    if len(batch) == 1000:
                        connection.executemany('INSERT INTO names VALUES (?,?)', batch)
                        self.progress += len(batch)
                        batch.clear()
            connection.executemany('INSERT INTO names VALUES (?,?)', batch)
            self.progress += len(batch)
            connection.execute('CREATE INDEX ascending_names ON names(name ASC, serial ASC)')
            connection.commit()
            with self.lock:
                self.connection = connection
            self.ready.set()
            self.cancel.wait()
        except (sqlite3.Error, OSError) as exc:
            if not self.cancel.is_set():
                self.error = str(exc)
                self.ready.set()
        finally:
            with self.lock:
                self.connection = None
                if connection is not None:
                    connection.close()
            if directory is not None:
                directory.cleanup()

    def page(self, offset, limit, descending):
        with self.lock:
            if self.connection is None:
                return []
            direction = 'DESC' if descending else 'ASC'
            rows = self.connection.execute(
                f'SELECT serial FROM names ORDER BY name {direction}, serial {direction} LIMIT ? OFFSET ?',
                (limit, offset)).fetchall()
        return [int(row[0]) for row in rows]

    def close(self):
        self.cancel.set()


class ResidentOrder:
    def __init__(self, population):
        self.population = population
        self.stamp = None
        self.spans = []
        self.ends = []
        self.name_rows = None
        self.name_index = None
        self.sort = ('id', False)

    def close(self):
        if self.name_index is not None:
            self.name_index.close()
            self.name_index = None

    def configure(self, key, descending=False):
        if key not in COLUMNS:
            raise ValueError('Unknown resident sort column.')
        p = self.population
        stamp = (p.revision, p.day, p.total)
        if stamp != self.stamp:
            self.close()
            self.name_rows = None
            self.stamp = stamp
        self.sort = key, descending
        if key != 'name' and self.name_index is not None and not self.name_index.ready.is_set():
            self.close()
        if key == 'name':
            if p.total <= 50_000:
                if self.name_rows is None:
                    self.name_rows = sorted((p.resident(serial)['name'].casefold(), serial)
                                            for c in p.cohorts for serial in range(c.first, c.first+c.count))
            elif self.name_index is None:
                self.name_index = NameIndex(p)
            return
        spans = []
        for c in p.cohorts:
            if key == 'gender':
                for parity, gender in ((0, 'Male'), (1, 'Female')):
                    first = c.first + (parity - c.first) % 2
                    count = max(0, (c.first+c.count-first+1)//2)
                    if count:
                        spans.append((gender, first, count, 2))
            else:
                value = c.first if key == 'id' else max(0, (p.day-c.born)//YEAR) if key == 'age' else getattr(c, key)
                spans.append((value, c.first, c.count, 1))
        spans.sort(key=lambda span: (span[0], span[1]), reverse=descending)
        self.spans = [(first+(count-1)*stride if descending else first,
                       count, -stride if descending else stride) for _, first, count, stride in spans]
        self.ends = []
        count = 0
        for _, number, _ in self.spans:
            count += number
            self.ends.append(count)

    @property
    def ready(self):
        return self.sort[0] != 'name' or self.name_index is None or self.name_index.ready.is_set()

    def page(self, offset=0, limit=50):
        if type(offset) is not int or offset < 0 or not 1 <= limit <= 200:
            raise ValueError('Invalid resident view range.')
        key, descending = self.sort
        p = self.population
        if (p.revision, p.day, p.total) != self.stamp:
            self.configure(key, descending)
        if key == 'name':
            if self.name_rows is not None:
                if descending:
                    start = max(0, len(self.name_rows)-offset-limit)
                    stop = max(0, len(self.name_rows)-offset)
                    serials = [serial for _, serial in reversed(self.name_rows[start:stop])]
                else:
                    serials = [serial for _, serial in self.name_rows[offset:offset+limit]]
            elif self.name_index.ready.is_set() and not self.name_index.error:
                serials = self.name_index.page(offset, limit, descending)
            else:
                return []
        else:
            serials = []
            i = bisect_right(self.ends, offset)
            while i < len(self.spans) and len(serials) < limit:
                before = self.ends[i-1] if i else 0
                first, count, stride = self.spans[i]
                skip = max(0, offset-before)
                take = min(count-skip, limit-len(serials))
                serials.extend(first+(skip+j)*stride for j in range(take))
                offset = self.ends[i]
                i += 1
        return [p.resident(serial) for serial in serials]


class ResidentTable(ttk.Frame):
    def __init__(self, parent, population, on_select, offset=0):
        super().__init__(parent)
        self.population = population
        self.order = ResidentOrder(population)
        self.order.configure('id')
        self.top = offset
        self.visible = 12
        self.on_select = on_select
        self.poll = None
        self.closed = False
        navigation = ttk.Frame(self)
        navigation.pack(fill='x')
        self.range_label = ttk.Label(navigation)
        self.range_label.pack(side='left')
        ttk.Button(navigation, text='First', command=lambda: self.move(0)).pack(side='right')
        ttk.Button(navigation, text='Last', command=lambda: self.move(population.total)).pack(side='right')
        ttk.Label(navigation, text='Go to row: ').pack(side='left', padx=(15, 0))
        self.jump = tk.StringVar()
        entry = ttk.Entry(navigation, textvariable=self.jump, width=12)
        entry.pack(side='left')
        entry.bind('<Return>', lambda event: self.jump_to_row())
        ttk.Button(navigation, text='Go', command=self.jump_to_row).pack(side='left')
        listing = ttk.Frame(self)
        listing.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(listing, columns=COLUMNS, displaycolumns=COLUMNS[1:], show='headings', height=9)
        for column, width in zip(COLUMNS, (75, 195, 45, 65, 85, 75, 135)):
            self.tree.heading(column, text=column.title(), command=lambda column=column: self.sort_by(column))
            self.tree.column(column, width=width, minwidth=35)
        self.scroll = ttk.Scrollbar(listing, command=self.scroll_to)
        self.scroll.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.selected)
        self.tree.bind('<MouseWheel>', self.wheel)
        self.tree.bind('<Button-4>', lambda event: self.shift(-3))
        self.tree.bind('<Button-5>', lambda event: self.shift(3))
        for key in ('Prior', 'Next', 'Home', 'End', 'Up', 'Down'):
            self.tree.bind('<'+key+'>', lambda event, key=key: self.keyboard(key))
        self.tree.bind('<Configure>', self.resize)
        self.bind('<Destroy>', self.destroyed)
        self.render()

    def sort_by(self, column):
        old, reverse = self.order.sort
        self.order.configure(column, not reverse if old == column else False)
        self.top = 0
        self.on_select(None)
        for key in COLUMNS:
            suffix = (' ▼' if self.order.sort[1] else ' ▲') if key == column else ''
            self.tree.heading(key, text=key.title()+suffix)
        self.render()

    def render(self):
        if self.closed:
            return
        self.top = max(0, min(self.top, max(0, self.population.total-self.visible)))
        self.tree.delete(*self.tree.get_children())
        self.tree.yview_moveto(0)
        if not self.order.ready:
            index = self.order.name_index
            self.range_label.config(text=f'Sorting all names: {index.progress:,}/{self.population.total:,}…')
            if self.poll is None:
                self.poll = self.after(150, self.poll_names)
            return
        if self.order.name_index and self.order.name_index.error and self.order.sort[0] == 'name':
            self.range_label.config(text='Name sorting failed: '+self.order.name_index.error)
            return
        for person in self.order.page(self.top, min(200, max(50, self.visible))):
            self.tree.insert('', 'end', iid=str(person['serial']), values=(person['serial'], person['name'], person['age'],
                             person['gender'], person['status'], f"Rank {person['rank']}" if person['rank'] else 'Mortal', person['job']))
        total = self.population.total
        self.range_label.config(text=f'{self.top+1 if total else 0:,}–{min(total, self.top+self.visible):,} of {total:,} residents')
        self.scroll.set(self.top/max(1, total), min(1, (self.top+self.visible)/max(1, total)))

    def poll_names(self):
        self.poll = None
        self.render()

    def move(self, offset):
        self.top = int(offset)
        self.render()

    def shift(self, rows):
        self.move(self.top+rows)
        return 'break'

    def scroll_to(self, operation, value, units=None):
        if operation == 'moveto':
            self.move(int(float(value)*self.population.total))
        elif operation == 'scroll':
            self.shift(int(value)*(self.visible if units == 'pages' else 1))

    def wheel(self, event):
        return self.shift(-int(event.delta/120)*3)

    def keyboard(self, key):
        if key == 'Home': self.move(0)
        elif key == 'End': self.move(self.population.total)
        elif key == 'Prior': self.shift(-self.visible)
        elif key == 'Next': self.shift(self.visible)
        else:
            rows = self.tree.get_children()
            focused = self.tree.focus()
            index = rows.index(focused) if focused in rows else (-1 if key == 'Down' else 1)
            index += 1 if key == 'Down' else -1
            if index < 0:
                self.shift(-1); rows = self.tree.get_children(); index = 0
            elif index >= self.visible:
                self.shift(1); rows = self.tree.get_children(); index = min(self.visible-1, len(rows)-1)
            if rows:
                self.tree.focus(rows[index]); self.tree.selection_set(rows[index])
                self.selected()
        return 'break'

    def selected(self, event=None):
        serial = self.tree.focus()
        if serial and self.tree.exists(serial):
            self.on_select(self.population.resident(int(serial)))

    def resize(self, event):
        row_height = ttk.Style().lookup('Treeview', 'rowheight') or 20
        visible = max(1, min(200, (event.height-25)//int(row_height)))
        if visible != self.visible:
            self.visible = visible
            self.render()

    def jump_to_row(self):
        value = self.jump.get().replace(',', '').strip()
        if value.isdecimal() and len(value) <= 32:
            self.move(max(0, int(value)-1))

    def destroyed(self, event):
        if event.widget is self:
            self.closed = True
            if self.poll is not None:
                self.after_cancel(self.poll)
            self.order.close()
