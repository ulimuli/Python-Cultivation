"""Embedded cultivation sheet; its sea reads a bounded player-state snapshot."""
import tkinter as tk
from tkinter import ttk

from aperture_canvas import ApertureCanvas
from cultivation import aptitude, barrier, grade, rank_of, stage_of, STAGES, WALLS, ESSENCE
from simulation_time import time_action
from ui_bindings import bind_owned, release_owned


def _text(widget, value):
    if widget.cget('text') != value:
        widget.configure(text=value)


class AperturePanel(ttk.Frame):
    def __init__(self, parent, game):
        super().__init__(parent, padding=(4, 4))
        self.game, self.frame = game, self
        self._closed = False
        self._refresh_job = self._layout_job = self._host_job = None
        self._snapshot = self._layout_key = None
        self._mode = None
        self._palette = dict(game.ui_theme.colors)
        self.buttons = {}
        self._labels = []
        self._pane = game.overlay._scroll_body
        self._pane.horizontal = False
        self._pane.horizontal_scroll.grid_remove()

        self.left = self._card(self, 'CULTIVATION')
        self.rank_label = self._label(self.left, style='ApertureRank.TLabel')
        self.stage_label = self._label(self.left, style='Muted.TLabel')
        self._section(self.left, 'APTITUDE')
        self.grade_label = self._label(self.left, style='Title.TLabel')
        self.capacity_label = self._label(self.left, style='Muted.TLabel')
        self._section(self.left, 'PRIMEVAL ESSENCE')
        self.essence_label = self._label(self.left, style='ApertureMetric.TLabel')
        self.essence_type = self._label(self.left)
        self.enriched_label = self._label(self.left, style='Muted.TLabel')
        ttk.Separator(self.left).pack(fill='x', pady=14)
        self.recovery_label = self._label(self.left, style='Muted.TLabel')

        self.hero = ttk.Frame(self, style='Shell.TFrame', padding=(10, 8))
        self.canvas = None
        if rank_of(game.rea) <= 5:
            self.canvas = ApertureCanvas(self.hero, width=430, height=430)
            self.canvas.pack(fill='both', expand=True)
            game.aperture_art = self.canvas
        self.sea_caption = ttk.Label(self.hero, text='', anchor='center',
                                     style='ApertureCaption.TLabel', wraplength=360)
        self.sea_caption.pack(fill='x', pady=(6, 8))

        self.right = self._card(self, 'APERTURE WALL')
        self.wall_label = self._label(self.right, style='Title.TLabel')
        self._section(self.right, 'NURTURE PROGRESS')
        self.progress_label = self._label(self.right, style='Title.TLabel')
        self.progress = ttk.Progressbar(self.right, maximum=100, length=150)
        self.progress.pack(fill='x', pady=(8, 14))
        self.wall_status = self._label(self.right, style='Accent.TLabel')
        self.wall_detail = self._label(self.right, style='Muted.TLabel')

        # This sibling of the scroll pane stays reachable even at large fonts.
        self.footer = ttk.Frame(game.overlay, padding=(8, 10), style='ApertureCard.TFrame', relief='solid', borderwidth=1)
        self.footer.pack(side='bottom', fill='x', before=self._pane, pady=(10, 0))
        self.action_bar = ttk.Frame(self.footer)
        self.action_bar.pack(fill='x')
        self.notice = ttk.Label(self.footer, text='', style='Muted.TLabel', wraplength=650)
        self._make_buttons()
        game.overlay._on_dismiss = self.close
        self.bind('<Configure>', self._queue_layout, add='+')
        self._pane_binding = self._pane.canvas.bind('<Configure>', self._queue_layout, add='+')
        self.footer.bind('<Configure>', self._queue_layout, add='+')
        self.bind('<Map>', self._mapped, add='+')
        self.bind('<Unmap>', self._unmapped, add='+')
        self.bind('<Destroy>', self._destroyed, add='+')
        bind_owned(self,game.root,'<Configure>',self._queue_host)
        self.refresh()
        self._queue_layout()

    def _card(self, parent, title):
        card = ttk.Frame(parent, padding=18, borderwidth=1, relief='solid', style='ApertureCard.TFrame')
        ttk.Label(card, text=title, style='Accent.TLabel').pack(anchor='w', pady=(0, 12))
        return card

    def _label(self, parent, **kwargs):
        label = ttk.Label(parent, text='', wraplength=210, **kwargs)
        label.pack(anchor='w', fill='x', pady=2)
        self._labels.append(label)
        return label

    def _section(self, parent, title):
        ttk.Separator(parent).pack(fill='x', pady=14)
        ttk.Label(parent, text=title, style='Accent.TLabel').pack(anchor='w', pady=(0, 7))

    def _make_buttons(self):
        self._button_signature = (bool(self.game.aperture['awakened']),rank_of(self.game.rea)<=5,
                                  bool(self.game.academy.get('journey')))
        if not self.game.aperture['awakened']:
            self._button('ceremony', 'Return to awakening ceremony', self.game.show_academy, True)
            return
        if rank_of(self.game.rea) <= 5:
            self._button('schedule','Schedule',self.game.time_manager,True)
            self._button('stone','Plan stone absorption',lambda:self.game.plan_action('stone'))
            self._button('breakthrough', 'Breakthrough', self.breakthrough)
        self._button('gu', 'Gu worms', self.game.show_gu)
        if self.game.academy.get('journey'):
            self._button('journal', 'Journal', self.game.show_journal)

    def _button(self, key, label, command, primary=False):
        self.buttons[key] = ttk.Button(self.action_bar, text=label, command=command,
                                       style='Primary.TButton' if primary else 'TButton')

    def _read(self):
        from aperture import recovery
        from field_combat import active
        g = self.game
        awake = bool(g.aperture['awakened'])
        rank, stage = rank_of(g.rea), stage_of(g.rea)
        mortal = rank <= 5
        capacity = aptitude(g) if awake else 0
        from aperture import residual_volume, composition
        ordinary = residual_volume(g) + float(g.aperture['essence']) if awake and mortal else 0
        gu = getattr(g, 'gu', None)
        enriched = float(gu.state.get('enriched', 0)) if gu and awake and mortal else 0
        strain = bool(gu and gu.now < gu.state.get('strain_until', 0))
        blocked = ('Finish your journey before practicing.' if g.loc_sys.ttt else
                   'Resolve the encounter before practicing.' if active(g) else '')
        return (awake, mortal, rank, stage, capacity, ordinary, enriched,
                float(g.cue), float(g.acr), recovery(g) if awake and mortal else 0,
                g.loc_sys.primeval_stones, strain, blocked, barrier(g) if awake else '',
                bool(g.academy.get('journey')),composition(g) if awake and mortal else '',getattr(g, 'aperture_notice', ''))

    def refresh(self):
        if self._closed:
            return
        values = self._read()
        if values == self._snapshot:
            return
        self._snapshot = values
        (awake, mortal, rank, stage, capacity, ordinary, enriched, progress, required,
         regen, stones, strain, blocked, limit, journey, layers, notice) = values
        if (awake,mortal,journey) != self._button_signature:
            for button in self.buttons.values():button.destroy()
            self.buttons.clear()
            self._make_buttons()
            self._layout_key = None
        if not awake:
            texts = ('Mortal', 'Awaiting awakening', 'Unrevealed', 'Aptitude not yet measured',
                     '—', 'Primeval sea not formed', '', 'Recovery unavailable',
                     'Not yet formed', '—', 'Awakening ceremony', 'Open your aperture at the academy.')
            caption = 'An aperture will form during the awakening ceremony.'
        elif not mortal:
            texts = (f'Rank {rank}', 'Gu Immortal', f'{grade(capacity)} grade', f'{capacity:g}% aptitude',
                     '—', 'Immortal aperture', '', '', 'Immortal aperture', '—',
                     'Mortal cultivation complete', 'Immortal-aperture cultivation is not implemented.')
            caption = 'Immortal apertures require a separate cultivation system.'
        else:
            from cultivation import pressure
            energy, price = pressure(self.game.rea)
            total = ordinary + enriched
            status = ('Mortal peak' if self.game.rea == 20 else 'Wall ready' if progress >= required and not limit else
                      'Breakthrough blocked' if progress >= required and limit else 'Nurturing')
            detail = blocked or (str(limit) if progress >= required and limit else
                                'Recover from vital Gu backlash.' if strain else
                                'Resolve your breakthrough to advance.' if progress >= required else
                                f'{max(0,required-progress):g} progress to the next stage')
            if progress<required and capacity and self.game.bls and not strain and not blocked:
                hours=(required-progress)*6000/(self.game.bls*capacity)
                detail+=f' · {hours:.1f}h at full ordinary nurture rate'
            if energy and not blocked and not (limit and progress >= required):
                detail += f' · Costs {energy} essence and {price} stones'
            texts = (f'Rank {rank}', STAGES[stage], f'{grade(capacity)} grade', f'{capacity:g}% capacity',
                     f'{total:.1f}%', f'{ESSENCE[rank-1]} essence',
                     layers,
                     f'Recovery +{regen:g} points / h', WALLS[stage],
                     f'{progress:.1f} / {required:g}', status, detail)
            from cultivation import realm
            caption = f'{realm(self.game.rea).essence} · quality ×{realm(self.game.rea).quality:,}'
            for key in ('stone', 'breakthrough'):
                enabled = not blocked
                if key == 'stone': enabled &= ordinary + enriched < capacity - 1e-9 and stones >= 1
                if key == 'breakthrough': enabled &= progress >= required and not limit
                self.buttons[key].state(['!disabled'] if enabled else ['disabled'])
        labels = (self.rank_label, self.stage_label, self.grade_label, self.capacity_label,
                  self.essence_label, self.essence_type, self.enriched_label, self.recovery_label,
                  self.wall_label, self.progress_label, self.wall_status, self.wall_detail)
        for label, text in zip(labels, texts):
            _text(label, text)
        _text(self.sea_caption, caption)
        self.progress.configure(value=min(100, max(0, progress/required*100)) if awake and mortal and required else 0)
        if self.canvas is not None:
            self.canvas.set_state(essence=ordinary, enriched=enriched, capacity=capacity,
                                  rank=min(rank, 5), stage=stage, awakened=awake,
                                  palette=self._palette)
        _text(self.notice, notice)
        if notice:
            if not self.notice.winfo_manager(): self.notice.pack(fill='x', pady=(8, 0))
        else:
            self.notice.pack_forget()
        self._queue_layout()

    @time_action
    def breakthrough(self):
        if not self._closed:
            # The existing progression screen owns requirements and costs.
            self.game.realms()
            if self.winfo_exists() and not self._closed:self.refresh()

    def _apply_gu_theme(self, colors):
        if self._closed:
            return
        self._palette = dict(colors)
        if self.canvas is not None:
            self.canvas.apply_palette(colors)
        self._layout_key = None
        self._queue_layout()
        self._queue_host()

    def _queue_host(self,event=None):
        if self._closed:
            return
        shell = getattr(self.game,'shell',None)
        if event is not None and event.widget not in (self.game.root,getattr(shell,'stage',None)):
            return
        self._cancel('_host_job')
        self._host_job = self.after(120,self._fit_host)

    def _fit_host(self):
        self._host_job = None
        if self._closed:
            return
        game = self.game
        shell = getattr(game,'shell',None)
        docked = bool(shell and game.root.winfo_width()>=1150 and shell.stage.winfo_height()>=620)
        parent = shell.stage if docked else game.root
        if game.overlay.master is not parent:
            # Compact windows need the entire root, while larger windows keep
            # the world header visible. Only crossing this boundary rebuilds.
            game.show_aperture()
        elif docked:
            game.overlay.place_configure(relwidth=0,width=min(1000,parent.winfo_width()-260))

    def _queue_layout(self, event=None):
        if not self._closed and self._layout_job is None:
            self._layout_job = self.after_idle(self._layout)

    def _layout(self):
        self._layout_job = None
        if self._closed or not self.winfo_exists():
            return
        width = max(1, self.winfo_width())
        scale = getattr(self.game.display_settings, 'ui_scale', 100)/100
        viewport_h = self._pane.canvas.winfo_height()
        mode = 'wide' if width >= 1080*scale else 'paired' if width >= 650*scale else 'stacked'
        footer_w = max(1, self.footer.winfo_width()-20)
        key = width, viewport_h, mode, scale, footer_w
        if key == self._layout_key:
            return
        self._layout_key = key
        if mode != self._mode:
            self._mode = mode
            for widget in (self.left, self.hero, self.right): widget.grid_forget()
            for column in range(3): self.columnconfigure(column, weight=0, minsize=0, uniform='')
            if mode == 'wide':
                self.columnconfigure(1, weight=1)
                self.left.grid(row=0, column=0, sticky='new', padx=(0, 12))
                self.hero.grid(row=0, column=1, sticky='nsew')
                self.right.grid(row=0, column=2, sticky='new', padx=(12, 0))
            elif mode == 'paired':
                self.columnconfigure(0, weight=1, uniform='aperture')
                self.columnconfigure(1, weight=1, uniform='aperture')
                self.hero.grid(row=0, column=0, columnspan=2, sticky='nsew', pady=(0, 12))
                self.left.grid(row=1, column=0, sticky='new', padx=(0, 6))
                self.right.grid(row=1, column=1, sticky='new', padx=(6, 0))
            else:
                self.columnconfigure(0, weight=1, uniform='')
                self.hero.grid(row=0, column=0, sticky='nsew', pady=(0, 12))
                self.left.grid(row=1, column=0, sticky='new', pady=(0, 12))
                self.right.grid(row=2, column=0, sticky='new')
        if self.canvas is not None:
            height = (max(320,min(900,viewport_h-62)) if mode == 'wide' else
                      min(480,max(240,viewport_h-round(45*scale))))
            if int(self.canvas.cget('height')) != height: self.canvas.configure(height=height)
        card_width = round(220*scale) if mode == 'wide' else max(170, (width-48)//(2 if mode == 'paired' else 1)-35)
        for label in self._labels:
            label.configure(wraplength=card_width)
        self.sea_caption.configure(wraplength=max(180, self.hero.winfo_width()-24))
        self.notice.configure(wraplength=max(150, footer_w))
        # Equal action slots make a stable RPG bar; column widths never leak
        # across wrapped rows and push later controls outside the viewport.
        slot = max((button.winfo_reqwidth()+10 for button in self.buttons.values()),default=1)
        columns = max(1,min(len(self.buttons),int(footer_w//slot)))
        for column in range(6):
            self.action_bar.columnconfigure(column,weight=int(column<columns),uniform='actions' if column<columns else '')
        for index,button in enumerate(self.buttons.values()):
            button.grid_forget()
            button.grid(row=index//columns,column=index%columns,sticky='ew',padx=(0,8),pady=3)

    def _mapped(self, event):
        if event.widget is self:
            self._poll()

    def _unmapped(self, event):
        if event.widget is self:
            self._cancel('_refresh_job')

    def _poll(self):
        self._cancel('_refresh_job')
        if not self._closed and self.winfo_ismapped():
            self.refresh()
            self._refresh_job = self.after(250, self._poll)

    def _cancel(self, name):
        job = getattr(self, name, None)
        if job is not None:
            try: self.after_cancel(job)
            except tk.TclError: pass
            setattr(self, name, None)

    def close(self):
        self._closed = True
        self._cancel('_refresh_job')
        self._cancel('_layout_job')
        self._cancel('_host_job')
        release_owned(self)
        if self._pane_binding:
            try:self._pane.canvas.unbind('<Configure>',self._pane_binding)
            except tk.TclError:pass
            self._pane_binding = None

    def _destroyed(self, event):
        if event.widget is self:
            self.close()
            if self.footer.winfo_exists(): self.footer.destroy()
